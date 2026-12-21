"""The wind map as a GIS raster: values to click, contour and style in QGIS or any GIS program.

The map's grid is regular in latitude and longitude (terrain.Grid: metres from a reference point, at that point's
metres per degree), so it is written as it is, on WGS84 latitude and longitude (EPSG:4326), with no resampling: a GeoTIFF
when the rasterio package is there (the Windows setup program carries it), otherwise an ESRI ASCII grid with its .prj,
which every GIS program reads. Cells without a value hold -9999.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np

from .terrain import metres_per_degree

NODATA = -9999.0
WGS84_PRJ = ('GEOGCS["GCS_WGS_1984",DATUM["D_WGS_1984",SPHEROID["WGS_1984",6378137.0,298.257223563]],'
             'PRIMEM["Greenwich",0.0],UNIT["Degree",0.0174532925199433]]')


def geometry(grid) -> dict:
    """West and north edges and the cell size in degrees of a terrain.Grid."""
    m_lon, m_lat = metres_per_degree(grid.lat0)
    res = float(grid.res)
    dlon, dlat = res / m_lon, res / m_lat
    west = grid.lon0 + float(grid.x[0]) / m_lon - dlon / 2.0
    south = grid.lat0 + float(grid.y[0]) / m_lat - dlat / 2.0
    ny, nx = grid.shape
    return {"west": west, "south": south, "north": south + ny * dlat, "east": west + nx * dlon, "dlon": dlon, "dlat": dlat,
            "nx": nx, "ny": ny}


def write(stem, grid, values, use_rasterio: bool | None = None) -> Path:
    """stem: the path without its suffix. values[row, col] on the grid, row 0 the southern edge. Returns the file written."""
    stem = Path(stem)
    stem.parent.mkdir(parents=True, exist_ok=True)
    g = geometry(grid)
    top_down = np.where(np.isfinite(values), values, NODATA)[::-1, :].astype("float32")
    if use_rasterio is None:
        try:
            import rasterio  # noqa: F401, PLC0415
            use_rasterio = True
        except ImportError:
            use_rasterio = False
    if use_rasterio:
        import rasterio  # noqa: PLC0415
        from rasterio.transform import from_origin  # noqa: PLC0415
        path = stem.with_suffix(".tif")
        with rasterio.open(path, "w", driver="GTiff", height=g["ny"], width=g["nx"], count=1, dtype="float32",
                           crs="EPSG:4326", transform=from_origin(g["west"], g["north"], g["dlon"], g["dlat"]),
                           nodata=NODATA, compress="deflate") as dst:
            dst.write(top_down, 1)
            dst.update_tags(1, units="m/s", quantity="mean wind speed")
        return path
    path = stem.with_suffix(".asc")
    head = (f"ncols {g['nx']}\nnrows {g['ny']}\nxllcorner {g['west']:.10f}\nyllcorner {g['south']:.10f}\n"
            f"dx {g['dlon']:.12f}\ndy {g['dlat']:.12f}\nNODATA_value {NODATA:g}\n")
    with open(path, "w", encoding="ascii") as fh:
        fh.write(head)
        for row in top_down:
            fh.write(" ".join(f"{v:.3f}" for v in row) + "\n")
    stem.with_suffix(".prj").write_text(WGS84_PRJ, encoding="ascii")
    return path


def read_asc(path) -> tuple:
    """(header, values top-down) of an ESRI ASCII grid this module wrote: for the tests."""
    lines = Path(path).read_text(encoding="ascii").splitlines()
    head = {k.lower(): float(v) for k, v in (ln.split() for ln in lines[:7])}
    vals = np.array([[float(x) for x in ln.split()] for ln in lines[7:]])
    return head, vals
