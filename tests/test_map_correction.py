"""Correcting a wind map with masts (M9): reference cases worked by hand, the test that leaves each mast out, and the
map as given kept beside the corrected ones."""
from __future__ import annotations

import csv
import math

import numpy as np
import pytest

from bohemian_wind import correction as cor
from bohemian_wind import gridfile, toolbox


def _grid(n=80, d=0.005, lat0=1.0, lon0=36.0):
    return {"west": lon0, "south": lat0, "dlon": d, "dlat": d, "nx": n, "ny": n}


def _truth(g):
    lat, lon = gridfile.cell_centres(g)
    LAT, LON = np.meshgrid(lat, lon, indexing="ij")
    return 6.5 + np.sin((LAT - g["south"]) * 20.0) + 0.5 * np.cos((LON - g["west"]) * 15.0)


def _masts(path, g, truth, cells, height=100.0, scale=None):
    lat, lon = gridfile.cell_centres(g)
    with open(path, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["name", "lat", "lon", "height_m", "mean_ws"])
        for i, (r, c) in enumerate(cells):
            v = truth[r, c] * (scale[i] if scale else 1.0)
            w.writerow([f"M{i + 1}", f"{lat[r]:.6f}", f"{lon[c]:.6f}", height, f"{v:.6f}"])
    return path


CELLS = [(10, 10), (10, 70), (40, 40), (70, 15), (70, 65)]


def test_a_map_wrong_by_one_factor_everywhere_is_put_right_and_the_test_says_improved(tmp_path):
    g = _grid()
    truth = _truth(g)
    gridfile.write_geo(tmp_path / "map", g, truth * 0.90, use_rasterio=False)
    src = cor.MapSource(raster=tmp_path / "map.asc", raster_height_m=100)
    res = cor.assess(src, cor.read_masts(_masts(tmp_path / "m.csv", g, truth, CELLS)))
    assert res["factor"] == pytest.approx(1 / 0.9, rel=1e-3)                      # by hand: measured over mapped is 1/0.9 at every mast
    assert res["at_masts"]["bias_pct"] == pytest.approx(-10.0, abs=0.01)
    t = res["test"]
    assert t["tested"] and t["stats"]["original"]["mae_pct"] == pytest.approx(10.0, abs=0.01)
    assert t["stats"]["one_factor"]["mae_pct"] < 0.01 and t["stats"]["weighted"]["mae_pct"] < 0.01
    assert t["one_factor_verdict"] == t["weighted_verdict"] == "improved"


def test_a_right_map_gives_no_change_and_two_masts_cannot_be_tested(tmp_path):
    g = _grid()
    truth = _truth(g)
    gridfile.write_geo(tmp_path / "map", g, truth, use_rasterio=False)
    src = cor.MapSource(raster=tmp_path / "map.asc", raster_height_m=100)
    res = cor.assess(src, cor.read_masts(_masts(tmp_path / "m.csv", g, truth, CELLS)))
    assert res["test"]["one_factor_verdict"] == res["test"]["weighted_verdict"] == "no change"
    two = cor.assess(src, cor.read_masts(_masts(tmp_path / "two.csv", g, truth, CELLS[:2])))
    assert not two["test"]["tested"] and "stats" not in two["test"]
    assert cor.verdict(5.0, 4.5) == "improved" and cor.verdict(5.0, 4.6) == "no change" and cor.verdict(5.0, 5.5) == "worse"


def test_the_distance_weighting_matches_the_hand_formula_and_a_mast_never_predicts_itself(tmp_path):
    masts = [{"name": "A", "lat": 0.0, "lon": 0.0, "ratio": 1.10}, {"name": "B", "lat": 0.0, "lon": 0.2, "ratio": 0.95}]
    f = cor.one_factor([1.10, 0.95])
    assert f == pytest.approx(1.025)
    lat, lon = 0.0, 0.05
    dA, dB = cor.distance_km(lat, lon, 0.0, 0.0), cor.distance_km(lat, lon, 0.0, 0.2)
    assert float(dA) == pytest.approx(0.05 * math.pi / 180 * 6371.0, rel=1e-6)
    wA, wB, w0 = 1 / dA ** 2, 1 / dB ** 2, 1 / cor.RANGE_KM ** 2
    assert cor.weighted_ratio(lat, lon, masts, f) == pytest.approx((wA * 1.10 + wB * 0.95 + w0 * f) / (wA + wB + w0))
    assert cor.weighted_ratio(0.0, 0.0, masts, f) == pytest.approx(1.10, abs=0.002)        # at a mast, nearly its own ratio
    assert cor.weighted_ratio(5.0, 5.0, masts, f) == pytest.approx(f, abs=0.002)           # far from both, the one factor
    # one mast with a wild ratio: its own prediction comes from the others only
    g = _grid()
    truth = _truth(g)
    gridfile.write_geo(tmp_path / "map", g, truth, use_rasterio=False)
    src = cor.MapSource(raster=tmp_path / "map.asc", raster_height_m=100)
    res = cor.assess(src, cor.read_masts(_masts(tmp_path / "m.csv", g, truth, CELLS, scale=[1.5, 1, 1, 1, 1])))
    m1 = next(r for r in res["test"]["rows"] if r["name"] == "M1")
    assert m1["original_pct"] == pytest.approx(-100 / 3, abs=0.01)                          # the map is a third low there
    assert m1["one_factor_pct"] == pytest.approx(m1["original_pct"], abs=0.01)             # the others' factor is 1: unchanged
    assert m1["weighted_pct"] == pytest.approx(m1["original_pct"], abs=0.01)


def test_the_tool_keeps_the_map_as_given_and_refuses_what_it_cannot_compare(tmp_path):
    g = _grid()
    truth = _truth(g)
    gridfile.write_geo(tmp_path / "map", g, truth * 0.95, use_rasterio=False)
    masts = _masts(tmp_path / "m.csv", g, truth, CELLS)
    with open(masts, "a", newline="", encoding="utf-8") as fh:
        csv.writer(fh).writerows([["High mast", 1.2, 36.2, 140, 8.0], ["Far away", 5.0, 40.0, 100, 7.0]])
    rec = toolbox.run("map_correction", {"source": "file", "map_file": str(tmp_path / "map.asc"), "map_height_m": 100,
                                         "masts": str(masts), "lat": 1.2, "lon": 36.2}, out=tmp_path / "run")
    r = rec["result"]
    assert r["data"]["masts_used"] == 5 and r["data"]["masts_given"] == 7
    why = {x["name"]: x["why"] for x in r["data"]["left_out"]}
    assert "140 m" in why["High mast"] and "outside" in why["Far away"]                    # no shear assumed, no value invented
    files = {f["file"] for f in r["files"]}
    stem = "tif" if gridfile.has_rasterio() else "asc"
    assert {f"map_as_given_100m.{stem}", f"map_one_factor_100m.{stem}", f"map_distance_weighted_100m.{stem}"} <= files
    gk, kept = gridfile.read(tmp_path / "run" / f"map_as_given_100m.{stem}")
    lat, lon = gridfile.cell_centres(gk)
    for la, lo in ((lat[3], lon[4]), (lat[-2], lon[-3])):                                   # the map as given, cell for cell
        assert gridfile.value_at(gk, kept, la, lo) == pytest.approx(gridfile.value_at(g, truth * 0.95, la, lo), abs=1e-3)
    p = r["data"]["point"]
    assert p["original_ms"] == pytest.approx(gridfile.value_at(g, truth * 0.95, 1.2, 36.2), abs=1e-3)
    assert p["one_factor_ms"] == pytest.approx(p["original_ms"] / 0.95, rel=1e-3)
    assert "Each mast predicted from the others only" in r["headline"] and r["data"]["test"]["one_factor_verdict"] == "improved"
    assert any("not used" in c for c in r["cautions"])
    with pytest.raises(toolbox.ToolError, match="height of the wind"):
        toolbox.run("map_correction", {"source": "file", "map_file": str(tmp_path / "map.asc"), "masts": str(masts)}, out=tmp_path / "r2")
    bad = tmp_path / "bad.csv"
    bad.write_text("name,lat,lon,height\nX,1,36,100\n", encoding="utf-8")
    with pytest.raises(toolbox.ToolError, match="mean_ws"):
        toolbox.run("map_correction", {"source": "file", "map_file": str(tmp_path / "map.asc"), "map_height_m": 100, "masts": str(bad)},
                    out=tmp_path / "r3")


def test_an_esri_grid_with_a_cell_size_and_a_centre_origin_is_read_where_it_says(tmp_path):
    p = tmp_path / "g.asc"
    p.write_text("ncols 3\nnrows 2\nxllcenter 36.05\nyllcenter 1.05\ncellsize 0.1\nNODATA_value -1\n1 2 3\n4 -1 6\n", encoding="ascii")
    g, v = gridfile.read(p)
    assert g["west"] == pytest.approx(36.0) and g["south"] == pytest.approx(1.0) and g["north"] == pytest.approx(1.2)
    assert gridfile.value_at(g, v, 1.15, 36.05) == 1.0 and gridfile.value_at(g, v, 1.05, 36.25) == 6.0
    assert math.isnan(gridfile.value_at(g, v, 1.05, 36.15)) and math.isnan(gridfile.value_at(g, v, 2.0, 36.05))


@pytest.mark.skipif(not gridfile.has_rasterio(), reason="the atlas files are GeoTIFFs: needs rasterio")
def test_the_atlas_is_read_at_each_masts_height_between_its_layers(tmp_path):
    g = _grid(n=40)
    truth = _truth(g)
    gridfile.write_geo(tmp_path / "XYZ_wind-speed_50m", g, truth * 0.9, use_rasterio=True)
    gridfile.write_geo(tmp_path / "XYZ_wind-speed_100m", g, truth, use_rasterio=True)
    src = cor.MapSource(atlas_dir=tmp_path)
    lat, lon = gridfile.cell_centres(g)
    v, why = src.at(lat[5], lon[7], 75.0)
    alpha = math.log(1 / 0.9) / math.log(2)
    assert not why and v == pytest.approx(truth[5, 7] * 0.9 * 1.5 ** alpha, rel=1e-4)      # the power law the two layers give
    gw, vw = src.window(lat[2], lon[2], lat[20], lon[20], 100.0)
    assert gridfile.value_at(gw, vw, lat[10], lon[10]) == pytest.approx(truth[10, 10], rel=1e-5)
