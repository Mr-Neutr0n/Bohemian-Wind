"""What a GIS program (the QGIS plugin) needs from the engine: the wind map as a raster, the cautions in `results`, and
a window that notices a run made from outside it.

Fixed before the first run: the raster sits where the map's own grid does, cell for cell (corners and the value at a
cell centre equal to the grid's, to a thousandth of a m/s), on WGS84; both the GeoTIFF and the ASCII grid are written
when asked; the pack carries the raster; `results` lists each step's cautions; the application's window takes a
project.json written by another program as it now is, and a change made in the window afterwards keeps the other
program's change."""
import json
import sys
from datetime import date
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from bohemian_wind import demo, gridfile, provenance  # noqa: E402
from bohemian_wind.project import Project  # noqa: E402
from bohemian_wind.terrain import Grid  # noqa: E402


@pytest.fixture(scope="module")
def project(tmp_path_factory):
    p = demo.create(tmp_path_factory.mktemp("gis") / "Demo Ridge", today=date(2026, 11, 18))
    for s in ("data", "longterm", "map"):
        p.run(s, log=lambda m: None)
    return p


def test_the_wind_map_is_written_as_a_raster_on_its_own_grid(project, tmp_path):
    res = project.result("map")
    assert res.get("raster") and (project.folder / res["raster"]).is_file()
    wf = project.wind_field(float(res["height_m"]), log=lambda m: None)
    g = gridfile.geometry(wf.grid)
    path = gridfile.write(tmp_path / "w", wf.grid, wf.mean_ws, use_rasterio=False)
    head, vals = gridfile.read_asc(path)
    assert (path.with_suffix(".prj")).read_text().startswith('GEOGCS["GCS_WGS_1984"')
    assert head["ncols"] == wf.grid.shape[1] and head["nrows"] == wf.grid.shape[0]
    assert head["xllcorner"] == pytest.approx(g["west"], abs=1e-9) and head["yllcorner"] == pytest.approx(g["south"], abs=1e-9)
    r, c = wf.grid.shape[0] // 3, wf.grid.shape[1] // 2                    # one cell, by its centre's latitude and longitude
    lat, lon = wf.grid.to_latlon(wf.grid.x[c], wf.grid.y[r])
    col = int((float(lon) - head["xllcorner"]) / head["dx"])
    row = int((head["yllcorner"] + head["nrows"] * head["dy"] - float(lat)) / head["dy"])
    assert vals[row, col] == pytest.approx(float(wf.mean_ws[r, c]), abs=0.001)
    rasterio = pytest.importorskip("rasterio")
    tif = gridfile.write(tmp_path / "w", wf.grid, wf.mean_ws, use_rasterio=True)
    with rasterio.open(tif) as src:
        assert src.crs.to_epsg() == 4326 and src.bounds.left == pytest.approx(g["west"]) and src.bounds.top == pytest.approx(g["north"])
        v = list(src.sample([(float(lon), float(lat))]))[0][0]
        assert v == pytest.approx(float(wf.mean_ws[r, c]), abs=0.001)


def test_results_carry_each_steps_cautions(project):
    rec = provenance.record(project)
    for step in ("data", "longterm", "map"):
        assert isinstance(rec["steps"][step]["cautions"], list)
    project.s["results"]["map"]["warnings"] = list(project.s["results"]["map"].get("warnings") or []) + ["An invented caution for the test."]
    try:
        assert "An invented caution for the test." in provenance.record(project)["steps"]["map"]["cautions"]
    finally:
        project.s["results"]["map"]["warnings"].pop()


def test_the_window_takes_a_project_written_by_another_program(project, tmp_path):
    from bohemian_wind.app import server as srv
    app = srv.App()
    app.project = Project.open(project.folder)
    other = Project.open(project.folder)                                    # QGIS, or the command line
    other.s["environment"]["noise_limit_dba"] = 41.0
    import time
    time.sleep(0.02)
    other.save()
    assert app.project.changed_on_disk()
    st = app.state()
    assert st["project"]["environment"]["noise_limit_dba"] == 41.0 and st["app"]["reloaded_at"]
    def edit(p):                                                            # a setting changed in the window
        p.s["environment"]["flicker_hours_limit"] = 25.0
        p.save()
    app.change(edit)
    again = json.loads((project.folder / "project.json").read_text(encoding="utf-8"))
    assert again["environment"]["noise_limit_dba"] == 41.0 and again["environment"]["flicker_hours_limit"] == 25.0
    assert not app.project.changed_on_disk()
    other = Project.open(project.folder)
    other.s["environment"]["noise_limit_dba"] = 45.0
    other.s["environment"]["flicker_hours_limit"] = 30.0
    other.save()
