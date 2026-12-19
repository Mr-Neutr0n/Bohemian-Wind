"""A site without a mast: the wind climate from the Global Wind Atlas or from a table, and what the later steps
then say (a range, never a P90). Run: python -m pytest tests/test_resource.py -q"""
import json
import sys
from datetime import date
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from bohemian_wind import demo, resource  # noqa: E402
from bohemian_wind.project import Project, ProjectError  # noqa: E402


def atlas_files(folder, lat, lon, speeds=((50, 6.4), (100, 7.2), (150, 7.7)), k=2.3):
    rasterio = pytest.importorskip("rasterio")
    from rasterio.transform import from_origin
    folder.mkdir(parents=True, exist_ok=True)
    n, res = 400, 0.0025
    tf = from_origin(lon - n * res / 2, lat + n * res / 2, res, res)
    for h, v in speeds:
        with rasterio.open(folder / f"XXX_wind-speed_{h}m.tif", "w", driver="GTiff", height=n, width=n, count=1,
                           dtype="float32", crs="EPSG:4326", transform=tf) as dst:
            dst.write(np.full((n, n), v, "float32"), 1)
    if k:
        with rasterio.open(folder / "XXX_combined-Weibull-k_100m.tif", "w", driver="GTiff", height=n, width=n, count=1,
                           dtype="float32", crs="EPSG:4326", transform=tf) as dst:
            dst.write(np.full((n, n), k, "float32"), 1)
    return folder


def daily_file(path, days=730, seed=3):
    rng = np.random.default_rng(seed)
    wd = np.where(rng.random(days) < 0.7, rng.normal(90, 12, days), rng.uniform(0, 360, days)) % 360     # mostly from the east
    ws = np.where(np.abs(wd - 90) < 30, 8.0, 5.0) + rng.normal(0, 0.3, days)
    keys = [f"{d:%Y%m%d}" for d in (np.datetime64("2024-01-01") + np.arange(days)).astype("datetime64[D]").astype(object)]
    path.write_text(json.dumps({"properties": {"parameter": {"WS50M": dict(zip(keys, ws.round(2).tolist())),
                                                             "WD50M": dict(zip(keys, wd.round(1).tolist()))}}}), encoding="utf-8")
    return path


def test_atlas_climate_reads_speed_shape_shear_and_rose(tmp_path):
    g = atlas_files(tmp_path / "gwa", -5.0, 35.0)
    c = resource.atlas_climate(g, -5.0, 35.0, 100.0, rose_file=daily_file(tmp_path / "d.json"))
    assert c["mean_ws"] == pytest.approx(7.2, abs=1e-4) and c["weibull_k"] == pytest.approx(2.3, abs=1e-5)
    assert c["shear"]["alpha"] == pytest.approx(np.log(7.2 / 6.4) / np.log(2), abs=1e-4) and "not measured" in c["shear"]["basis"]
    assert c["source"]["measured"] is False and not resource.measured(c) and resource.measured({"height_m": 80})
    f = np.array([s["freq"] for s in c["sectors"]])
    m = np.array([s["mean"] for s in c["sectors"]])
    assert f.sum() == pytest.approx(1) and int(np.argmax(f)) == 3 and m[3] > m[9]          # east, and windier from there
    assert float((f * m).sum()) == pytest.approx(7.2, abs=1e-6)                            # the rose keeps the atlas mean
    # no rose, no shape layer, one height: said, not guessed
    g1 = atlas_files(tmp_path / "one", -5.0, 35.0, speeds=((100, 7.2),), k=None)
    c = resource.atlas_climate(g1, -5.0, 35.0, 100.0)
    assert c["no_direction"] and c["weibull_k"] == 2.0 and "assumed" in c["source"]["weibull_k"] and c["shear"]["alpha"] is None
    with pytest.raises(resource.ResourceError, match="do not cover"):
        resource.atlas_climate(g1, 40.0, 35.0)
    with pytest.raises(resource.ResourceError, match="No Global Wind Atlas"):
        resource.atlas_climate(tmp_path, -5.0, 35.0)
    with pytest.raises(resource.ResourceError, match="at least 300"):
        resource.atlas_climate(g1, -5.0, 35.0, rose_file=daily_file(tmp_path / "short.json", days=40))


def test_table_climate_and_its_refusals(tmp_path):
    t = tmp_path / "wind.csv"
    rows = ["height_m,100", "centre_deg,frequency,A,k"] + [f"{i * 30},{10 if i == 3 else 1},{9.0 if i == 3 else 7.0},2.2" for i in range(12)]
    t.write_text("\n".join(rows), encoding="utf-8")
    c = resource.table_climate(t)
    assert c["height_m"] == 100 and c["n_sectors"] == 12 and c["sectors"][3]["freq"] == pytest.approx(10 / 21)
    assert c["sectors"][3]["A"] == pytest.approx(9.0) and c["source"]["kind"] == "table" and not resource.measured(c)
    t.write_text("\n".join(rows[1:]), encoding="utf-8")
    with pytest.raises(resource.ResourceError, match="what height"):
        resource.table_climate(t)
    t.write_text("\n".join(rows[:5]), encoding="utf-8")
    with pytest.raises(resource.ResourceError, match="8, 12, 16 or 36"):
        resource.table_climate(t)
    t.write_text("height_m,100\ncentre_deg,share\n0,1", encoding="utf-8")
    with pytest.raises(resource.ResourceError, match="needs the columns"):
        resource.table_climate(t)


def test_range_follows_the_sensitivity():
    r = resource.energy_range(100.0, 2.0, 10.0)
    assert r["low_gwh"] == pytest.approx(81.0) and r["high_gwh"] == pytest.approx(121.0) and r["central_gwh"] == 100.0


def test_a_project_without_a_mast_gives_a_range_and_no_p90(tmp_path):
    pytest.importorskip("py_wake")
    p = demo.create(tmp_path / "Demo Ridge", today=date(2026, 11, 18))
    for step in ("data", "longterm", "map"):
        p.run(step, log=lambda m: None)
    mast_inputs = p.result("data")["inputs"]
    assert "source" not in mast_inputs and p.status("map") == "done"          # a mast project's marks are as they were
    g = atlas_files(tmp_path / "gwa", demo.LAT, demo.LON)
    p.update("data", {"source": "atlas", "atlas_dir": str(g), "rose": "file", "rose_file": str(daily_file(tmp_path / "d.json"))})
    assert p.status("data") == "stale"
    log = []
    p.run("data", log=log.append)
    d = p.result("data")
    assert d["measured"] is False and d["mean_ws"] == pytest.approx(7.2, abs=1e-3) and p.result("longterm") is None
    assert not p.measured() and p.speed_scale()["scale"] == 1.0 and "not measured" in p.speed_scale()["basis"]
    assert p.redo("layout") == ["map"]                                        # the wind map is redone; no long-term step
    with pytest.raises(ProjectError, match="nothing to correct"):
        p.run("longterm", log=lambda m: None)
    for step in ("map", "layout", "environment"):
        p.run(step, log=log.append)
    lay = p.result("layout")
    assert lay["uncertainty"] is None and lay["measured"] is False
    r = lay["range"]
    assert r["low_gwh"] < lay["p50_gwh"] < r["high_gwh"] and r["speed_pct"] == resource.ATLAS_SPEED_UNCERTAINTY_PCT
    text = " ".join(log) + json.dumps(lay)
    assert "P90" not in text and "p90" not in text and "no exceedance levels" in text
    assert "nobody measured" in lay["estimate_note"] and any("No wind was measured" in w for w in lay["warnings"])
    assert "error" in lay["hourly"]
    assert p.result("environment")["noise"]["n_receptors"] > 0
    with pytest.raises(ProjectError, match="measured wind"):
        p.run("pack", log=lambda m: None)
    assert Project.open(p.folder).result("layout")["range"]["low_gwh"] == r["low_gwh"]
    # and back to the mast: the mast's own results come again, with a P90
    p.update("data", {"source": "mast"})
    for step in ("data", "longterm", "map", "layout"):
        p.run(step, log=lambda m: None)
    assert p.result("layout")["uncertainty"]["p90_10_year"] > 0 and "range" not in p.result("layout")


def test_a_site_without_a_mast_needs_a_position(tmp_path):
    p = Project.create(tmp_path / "New site", "New site")
    p.update("data", {"source": "atlas"})
    with pytest.raises(ProjectError, match="reference point"):
        p.run("data", log=lambda m: None)
    p.update("site", {"lat": -5.0, "lon": 35.0})
    with pytest.raises(ProjectError, match="Global Wind Atlas GeoTIFF"):
        p.run("data", log=lambda m: None)
    p.update("data", {"source": "sodar"})
    with pytest.raises(ProjectError, match="'mast', 'atlas' or 'table'"):
        p.run("data", log=lambda m: None)
