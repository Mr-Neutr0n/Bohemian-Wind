"""Elevation tiles of the project's own terrain, for the optional 3D view of the site map.

The 3D view (MapLibre GL JS, loaded only when it is switched on) drapes the terrain picture, the wind map and the
site's shapes over the ground. It needs the ground's height as map tiles. They are made here, on request, from the
terrain grid the project already holds (terrain/grid.npz): nothing is downloaded. Each tile is 256 x 256 cells in the
web map's usual squares (zoom, x, y), its heights coded in the red, green and blue of a PNG in the "terrain-RGB"
scheme (height = -10000 + (R x 65536 + G x 256 + B) x 0.1 m). Outside the grid the lowest height of the grid is used,
so the edge of the area shows as flat ground, never as a cliff to sea level.
"""
from __future__ import annotations

import io
import math

import numpy as np

TILE = 256


def tile_bounds(z: int, x: int, y: int) -> tuple:
    """(west, south, east, north) of a web-map tile, in degrees."""
    n = 2.0 ** z

    def lat(yy):
        return math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * yy / n))))
    return x / n * 360.0 - 180.0, lat(y + 1), (x + 1) / n * 360.0 - 180.0, lat(y)


def heights(grid, z: int, x: int, y: int) -> np.ndarray:
    """Heights of one tile's cells, in metres, from the project's terrain grid."""
    n = 2.0 ** z
    px = (x + (np.arange(TILE) + 0.5) / TILE) / n
    py = (y + (np.arange(TILE) + 0.5) / TILE) / n
    lon = px * 360.0 - 180.0
    lat = np.degrees(np.arctan(np.sinh(np.pi * (1 - 2 * py))))
    LON, LAT = np.meshgrid(lon, lat)
    gx, gy = grid.to_xy(LAT.ravel(), LON.ravel())
    gx, gy = np.asarray(gx, float), np.asarray(gy, float)
    inside = np.asarray(grid.inside(gx, gy), bool)
    low = float(np.nanmin(grid.elev))
    h = np.full(gx.shape, low)
    if inside.any():
        h[inside] = np.asarray(grid.sample(gx[inside], gy[inside]), float)
    return np.where(np.isfinite(h), h, low).reshape(TILE, TILE)


def encode(h: np.ndarray) -> bytes:
    """A terrain-RGB PNG of heights in metres."""
    from PIL import Image  # noqa: PLC0415
    v = np.clip(np.round((h + 10000.0) * 10.0), 0, 256 ** 3 - 1).astype(np.int64)
    rgb = np.stack([(v >> 16) & 255, (v >> 8) & 255, v & 255], axis=-1).astype(np.uint8)
    buf = io.BytesIO()
    Image.fromarray(rgb, "RGB").save(buf, format="PNG")
    return buf.getvalue()


def decode(png: bytes) -> np.ndarray:
    from PIL import Image  # noqa: PLC0415
    a = np.asarray(Image.open(io.BytesIO(png)).convert("RGB"), dtype=np.int64)
    return -10000.0 + (a[..., 0] * 65536 + a[..., 1] * 256 + a[..., 2]) * 0.1


def tile(project, z: int, x: int, y: int) -> bytes:
    from .terrain import Grid  # noqa: PLC0415
    f = project.folder / "terrain" / "grid.npz"
    if not f.is_file():
        raise FileNotFoundError("The project has no terrain yet: run the wind map first.")
    if not (0 <= z <= 16 and 0 <= x < 2 ** z and 0 <= y < 2 ** z):
        raise ValueError("No such tile.")
    return encode(heights(Grid.load(f), z, x, y))
