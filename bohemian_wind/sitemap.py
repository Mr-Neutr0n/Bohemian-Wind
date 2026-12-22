"""What the interactive site map of a project shows, and what it saves back.

The map in the program is light: a terrain shading and the wind map as pictures, the boundary, the zones, the homes,
the mast and the turbines as shapes. It works with no connection; an online street map can be switched on, and says
so. A turbine dragged on the map, or a boundary drawn on it, is saved as a file of the project and the layout step
then runs from it. Full GIS work belongs in QGIS, through the plugin.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import numpy as np

MAX_HOMES = 4000
MOVED_NAME = "Moved on the map"
DRAWN_BOUNDARY = "constraints/boundary_drawn_on_the_map.geojson"


class SiteMapError(ValueError):
    pass


def _bounds(grid) -> list:
    half = grid.res / 2.0
    s, w = grid.to_latlon(float(grid.x[0]) - half, float(grid.y[0]) - half)
    n, e = grid.to_latlon(float(grid.x[-1]) + half, float(grid.y[-1]) + half)
    return [[float(s), float(w)], [float(n), float(e)]]


def _hillshade(grid, path: Path) -> None:
    import matplotlib  # noqa: PLC0415
    matplotlib.use("Agg")
    from matplotlib import pyplot as plt  # noqa: PLC0415
    from matplotlib.colors import LightSource  # noqa: PLC0415
    z = np.asarray(grid.elev, dtype=float)
    span = float(z.max() - z.min())
    if span < 1.0:
        rgb = np.full(z.shape + (3,), 0.93)
    else:
        rgb = LightSource(azdeg=315, altdeg=45).shade(z, cmap=matplotlib.colormaps["gist_earth"], blend_mode="soft", vert_exag=max(1.0, 300.0 / span),
                                                      dx=grid.res, dy=grid.res, vmin=z.min() - 0.6 * span, vmax=z.max() + 0.25 * span)[..., :3]
    plt.imsave(path, np.flipud(rgb))


def _wind(field, path: Path) -> dict:
    import matplotlib  # noqa: PLC0415
    matplotlib.use("Agg")
    from matplotlib import pyplot as plt  # noqa: PLC0415
    v = np.asarray(field.mean_ws, dtype=float)
    lo, hi = float(np.nanpercentile(v, 1)), float(np.nanpercentile(v, 99))
    rgba = matplotlib.colormaps["YlGn"](np.clip((v - lo) / max(hi - lo, 1e-6), 0, 1))
    rgba[..., 3] = np.where(np.isfinite(v), 0.72, 0.0)
    plt.imsave(path, np.flipud(rgba))
    return {"low_ms": round(lo, 2), "high_ms": round(hi, 2)}


def _features_geojson(feats: list, layer: str) -> list:
    out = []
    for f in feats:
        if f.kind == "point":
            g = {"type": "Point", "coordinates": [f.coords[0][1], f.coords[0][0]]}
        elif f.kind == "line":
            g = {"type": "LineString", "coordinates": [[p[1], p[0]] for p in f.coords]}
        else:
            g = {"type": "Polygon", "coordinates": [[[p[1], p[0]] for p in ring] for ring in f.coords]}
        out.append({"type": "Feature", "properties": {"layer": layer, "name": f.name}, "geometry": g})
    return out


def data(project) -> dict:
    """Everything the map draws, from what the project already holds. Nothing is downloaded here."""
    out = {"centre": None, "bounds": None, "overlays": [], "layers": {}, "turbines": [], "point": None, "notes": []}
    site = project.site(need_position=False) if project.result("data") else project.s["site"]
    if site.get("lat") is not None and site.get("lon") is not None:
        measured = bool(project.result("data")) and project.measured()
        out["centre"] = [float(site["lat"]), float(site["lon"])]
        out["point"] = {"lat": float(site["lat"]), "lon": float(site["lon"]), "label": "Met mast" if measured else "Reference point (no mast)"}
    gfile = project.folder / "terrain" / "grid.npz"
    if gfile.is_file():
        from .terrain import Grid  # noqa: PLC0415
        grid = Grid.load(gfile)
        out["bounds"] = _bounds(grid)
        shade = project.path("maps", "base_terrain.png")
        if not shade.is_file() or shade.stat().st_mtime < gfile.stat().st_mtime:
            _hillshade(grid, shade)
        out["overlays"].append({"key": "terrain", "name": "Terrain (works offline)", "file": project.rel(shade), "bounds": out["bounds"], "base": True})
        if project.result("map") and not project.stale_reason("map"):
            try:
                h = float(project.result("map").get("height_m") or project.s["map"]["height_m"])
                store = project.folder / "maps" / f"windfield_{h:g}m.npz"
                if store.is_file():
                    from .flow.fields import WindField  # noqa: PLC0415
                    wf = WindField.load(store)
                    pic = project.path("maps", f"overlay_wind_{h:g}m.png")
                    rng = _wind(wf, pic)
                    out["overlays"].append({"key": "wind", "name": f"Mean wind speed at {h:g} m ({rng['low_ms']:g} to {rng['high_ms']:g} m/s, light to dark)",
                                            "file": project.rel(pic), "bounds": _bounds(wf.grid), "base": False})
            except Exception as e:  # noqa: BLE001  (the map still opens without the wind picture)
                out["notes"].append(f"The wind map could not be drawn on the map: {e}")
    else:
        out["notes"].append("No terrain yet: run the wind map, or noise and shadow flicker, to get the terrain shading.")
    for kind, layer in (("boundary", "boundary"), ("exclusions", "zones"), ("receptors", "homes")):
        try:
            feats = project.features(kind)
        except Exception:  # noqa: BLE001
            feats = []
        if layer == "homes" and len(feats) > MAX_HOMES:
            out["notes"].append(f"{len(feats):,} homes: the first {MAX_HOMES:,} are drawn.")
            feats = feats[:MAX_HOMES]
        out["layers"][layer] = {"type": "FeatureCollection", "features": _features_geojson(feats, layer)}
    lay = project.result("layout")
    if lay:
        out["turbines"] = [{"id": q["id"], "lat": q["lat"], "lon": q["lon"], "p50_mwh": q.get("p50_mwh"), "wake_loss_pct": q.get("wake_loss_pct")}
                           for q in lay["positions"]]
        out["layout_stale"] = bool(project.stale_reason("layout"))
        out["rotor_m"] = (lay.get("turbine") or {}).get("rotor_m")
    if out["bounds"] is None and out["centre"]:
        la, lo = out["centre"]
        out["bounds"] = [[la - 0.07, lo - 0.07], [la + 0.07, lo + 0.07]]
    return out


def save_turbines(project, turbines: list) -> dict:
    """Turbines as they stand on the map become the positions step 4 takes as given. Returns how far each moved."""
    from . import layouts  # noqa: PLC0415
    lay = project.result("layout")
    if not lay:
        raise SiteMapError("There is no layout yet: run Layout and energy first, then move its turbines.")
    was = {q["id"]: q for q in lay["positions"]}
    known = [t for t in turbines or [] if not t.get("new")]
    extra = [t for t in turbines or [] if t.get("new")]
    if not known or {str(t.get("id")) for t in known} != set(was) or len(known) != len(was):
        raise SiteMapError("The turbines sent do not match the layout: reload the map.")
    from .terrain import metres_per_degree  # noqa: PLC0415
    moved, pos, added = [], [], []
    for t in known:
        try:
            lat, lon = float(t["lat"]), float(t["lon"])
        except (KeyError, TypeError, ValueError):
            raise SiteMapError(f"The position of {t.get('id')} is not a latitude and longitude.") from None
        if not (-90 <= lat <= 90 and -180 <= lon <= 180):
            raise SiteMapError(f"The position of {t['id']} is off the globe.")
        q = was[str(t["id"])]
        m_lon, m_lat = metres_per_degree(q["lat"])
        d = float(np.hypot((lon - q["lon"]) * m_lon, (lat - q["lat"]) * m_lat))
        if d > 1.0:
            moved.append({"id": q["id"], "moved_m": round(d)})
        pos.append({"id": q["id"], "lat": lat, "lon": lon})
    taken = set(was)
    width = max((len(m.group(1)) for m in (re.match(r"^T(\d+)$", i) for i in was) if m), default=2)
    nxt = max((int(m.group(1)) for m in (re.match(r"^T(\d+)$", i) for i in was) if m), default=0)
    for t in extra:                                  # a turbine added on the map: the next free name, T11 after T10
        try:
            lat, lon = float(t["lat"]), float(t["lon"])
        except (KeyError, TypeError, ValueError):
            raise SiteMapError("The position of an added turbine is not a latitude and longitude.") from None
        if not (-90 <= lat <= 90 and -180 <= lon <= 180):
            raise SiteMapError("An added turbine is off the globe.")
        nxt += 1
        while f"T{nxt:0{width}d}" in taken:
            nxt += 1
        name = f"T{nxt:0{width}d}"
        taken.add(name)
        added.append({"id": name, "was": str(t.get("id"))})
        pos.append({"id": name, "lat": lat, "lon": lon})
    if not moved and not added:
        return {"moved": [], "added": [], "file": None}
    f = layouts._path(project, MOVED_NAME, "geojson")      # noqa: SLF001
    f.write_text(json.dumps(layouts._geojson(pos), indent=1), encoding="utf-8")      # noqa: SLF001
    project.update("layout", {"positions_file": project.rel(f)})
    return {"moved": moved, "added": added, "file": project.rel(f)}


def save_boundary(project, ring: list) -> dict:
    """A boundary drawn on the map becomes the project's site boundary."""
    try:
        pts = [(float(p[0]), float(p[1])) for p in ring]
    except (TypeError, ValueError, IndexError):
        raise SiteMapError("The boundary is not a list of latitude and longitude pairs.") from None
    if len(pts) < 3:
        raise SiteMapError("A boundary needs at least three corners.")
    if any(not (-90 <= a <= 90 and -180 <= b <= 180) for a, b in pts):
        raise SiteMapError("A corner of the boundary is off the globe.")
    if pts[0] != pts[-1]:
        pts.append(pts[0])
    f = project.path(*DRAWN_BOUNDARY.split("/"))
    f.write_text(json.dumps({"type": "FeatureCollection", "name": "Site boundary drawn on the map", "features": [
        {"type": "Feature", "properties": {"name": "Drawn on the map"}, "geometry": {"type": "Polygon", "coordinates": [[[b, a] for a, b in pts]]}}]}, indent=1),
        encoding="utf-8")
    project.update("layout", {"boundary_file": DRAWN_BOUNDARY})
    return {"file": DRAWN_BOUNDARY, "corners": len(pts) - 1}
