"""The optional 3D view's elevation tiles (U9): made from the project's own terrain, nothing downloaded.

Fixed before the first run: a height survives coding and decoding to 0.1 m; a tile cell inside the grid has the grid's
own height there (to the 0.1 m of the code); outside the grid the lowest height is used, never sea level; the 3D view is
off by default and loads its library only when switched on; the library's licence is carried with it."""
import math
import sys
from datetime import date
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from bohemian_wind import demo, terrain3d  # noqa: E402
from bohemian_wind.terrain import Grid  # noqa: E402

STATIC = Path(__file__).resolve().parents[1] / "bohemian_wind" / "app" / "static"


def test_heights_survive_the_terrain_rgb_code():
    h = np.array([[-50.0, 0.0, 1234.5], [2961.3, 8848.8, 13.7]])
    assert np.allclose(terrain3d.decode(terrain3d.encode(np.pad(h, ((0, 254), (0, 253)))))[:2, :3], h, atol=0.051)


def test_a_tile_carries_the_projects_own_terrain(tmp_path):
    p = demo.create(tmp_path / "Demo Ridge", today=date(2026, 11, 18))
    p.run("data", log=lambda m: None)
    p.run("map", log=lambda m: None)
    g = Grid.load(p.folder / "terrain" / "grid.npz")
    z = 13
    lat0, lon0 = g.lat0, g.lon0
    n = 2 ** z
    x = int((lon0 + 180.0) / 360.0 * n)
    y = int((1 - math.asinh(math.tan(math.radians(lat0))) / math.pi) / 2 * n)
    got = terrain3d.decode(terrain3d.tile(p, z, x, y))
    w, s, e, nn = terrain3d.tile_bounds(z, x, y)
    checked = 0
    for i, j in ((40, 60), (128, 128), (200, 30)):           # cell centres checked against the grid by hand
        lon = w + (j + 0.5) / 256 * (e - w)
        py = (y + (i + 0.5) / 256) / n
        lat = math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * py))))
        gx, gy = g.to_xy(np.array([lat]), np.array([lon]))
        if bool(np.asarray(g.inside(gx, gy))[0]):
            assert got[i, j] == pytest.approx(float(np.asarray(g.sample(gx, gy))[0]), abs=0.06)
            checked += 1
    assert checked >= 2
    far = terrain3d.decode(terrain3d.tile(p, 3, 0, 0))                  # far from the site: flat at the grid's lowest
    assert np.allclose(far, float(np.nanmin(g.elev)), atol=0.06)
    with pytest.raises(ValueError):
        terrain3d.tile(p, 3, 9, 0)


def test_the_3d_view_is_off_by_default_and_its_library_is_loaded_only_on_request():
    js = (STATIC / "app.js").read_text(encoding="utf-8")
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    assert "maplibre" not in html                                        # nothing of it at start
    assert "const D3 = { on: false" in js and "load3dLib()" in js and "webgl()" in js
    lic = (STATIC / "vendor" / "maplibre" / "LICENSE.txt").read_text(encoding="utf-8")
    assert "MapLibre contributors" in lic and "Redistribution and use" in lic
