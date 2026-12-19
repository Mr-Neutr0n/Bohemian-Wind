"""A first look at a site from its boundary alone: wind indication, slope, homes, roads, power lines, substations and
protected areas, with what is known about each said in evidence states (evidence.py).

The map layers come from OpenStreetMap (ODbL, (c) OpenStreetMap contributors) through the public Overpass servers, or
from a saved Overpass answer; the wind from Global Wind Atlas files when a folder is given; the slope from SRTM. Nothing
here is a constraint study: it says what public sources show, what they do not show, and what nobody asked.
"""
from __future__ import annotations

import json
import math
import urllib.error
import urllib.parse
from pathlib import Path

import numpy as np

from . import evidence as ev
from .environment import constraints
from .environment.constraints import Feature
from .terrain import Grid, metres_per_degree

OSM_NAME = "OpenStreetMap"
OSM_CREDIT = "Map data (c) OpenStreetMap contributors, ODbL"
MARGIN_KM = 2.0                   # looked at beyond the boundary: a home just outside still hears the turbines
ROADS = "motorway|trunk|primary|secondary|tertiary"
SPARSE_PER_KM2 = 0.02             # fewer mapped things than this per km2 over the whole area asked: the map is thin here
DEFAULTS = {"home_setback_m": 500.0, "road_setback_m": 250.0, "line_setback_m": 250.0, "protected_buffer_m": 0.0,
            "slope_max_pct": 15.0, "density_mw_km2": 5.0}
LAYERS = (("homes", "Homes and other buildings"), ("roads", "Main roads"), ("power_lines", "Power lines"),
          ("substations", "Substations"), ("protected", "Protected areas"))


class SiteCheckError(ValueError):
    pass


def overpass_query(south: float, west: float, north: float, east: float) -> str:
    box = f"{south:.6f},{west:.6f},{north:.6f},{east:.6f}"
    return (f'[out:json][timeout:120];(way["building"]({box});relation["building"]({box});node["building"]({box}););'
            f'out tags center qt;(way["highway"~"^({ROADS})$"]({box});way["power"~"^(line|minor_line)$"]({box});'
            f'node["power"="substation"]({box});way["power"="substation"]({box});'
            f'way["boundary"~"^(protected_area|national_park)$"]({box});relation["boundary"~"^(protected_area|national_park)$"]({box});'
            f'way["leisure"="nature_reserve"]({box});relation["leisure"="nature_reserve"]({box}););out tags geom qt;')


def fetch(south: float, west: float, north: float, east: float, timeout: float = 90.0, log=print) -> dict:
    """The Overpass answer for the box, from the first public server that gives one. Needs internet."""
    from .environment import buildings  # noqa: PLC0415
    data = urllib.parse.urlencode({"data": overpass_query(south, west, north, east)}).encode()
    failure = None
    for url in buildings.OVERPASS_URLS:
        host = urllib.parse.urlsplit(url).netloc
        try:
            with buildings._open(url, data=data, timeout=timeout) as r:      # noqa: SLF001
                obj = json.loads(r.read())
            if isinstance(obj, dict) and "elements" in obj and "error" not in str(obj.get("remark") or "").lower():
                obj["_server"] = host
                return obj
            failure = ValueError(str(obj.get("remark") or "no list in the answer") if isinstance(obj, dict) else "not an answer")
        except (urllib.error.URLError, OSError, ValueError) as e:
            failure = e
        log(f"  no usable answer from {host}")
    raise SiteCheckError(f"OpenStreetMap could not be reached ({failure}).")


def _ring(geom) -> list:
    return [(float(p["lat"]), float(p["lon"])) for p in geom or [] if p and "lat" in p]


def parse(obj: dict) -> dict:
    """{layer: [Feature]} from an Overpass answer made with overpass_query."""
    out = {k: [] for k, _ in LAYERS}
    seen = set()
    for e in obj.get("elements") or []:
        ident = (e.get("type"), e.get("id"))
        if ident in seen and ident[1] is not None:
            continue
        seen.add(ident)
        t = e.get("tags") or {}
        name = str(t.get("name") or "")
        if "building" in t and t.get("building") != "no":
            c = e.get("center") or e
            if "lat" in c:
                out["homes"].append(Feature("point", [(float(c["lat"]), float(c["lon"]))], name, {"building": t["building"]}))
        elif "highway" in t:
            line = _ring(e.get("geometry"))
            if len(line) >= 2:
                out["roads"].append(Feature("line", line, name or str(t.get("ref") or ""), {"highway": t["highway"]}))
        elif t.get("power") in ("line", "minor_line"):
            line = _ring(e.get("geometry"))
            if len(line) >= 2:
                out["power_lines"].append(Feature("line", line, name, {"voltage": str(t.get("voltage") or "")}))
        elif t.get("power") == "substation":
            ring = _ring(e.get("geometry"))
            c = e if "lat" in e else ({"lat": float(np.mean([p[0] for p in ring])), "lon": float(np.mean([p[1] for p in ring]))} if ring else None)
            if c:
                out["substations"].append(Feature("point", [(float(c["lat"]), float(c["lon"]))], name, {"voltage": str(t.get("voltage") or "")}))
        elif t.get("boundary") in ("protected_area", "national_park") or t.get("leisure") == "nature_reserve":
            rings = [_ring(e.get("geometry"))] if e.get("type") == "way" else [
                _ring(m.get("geometry")) for m in e.get("members") or [] if m.get("role") in ("outer", "") and m.get("type") == "way"]
            for ring in rings:
                if len(ring) >= 3:
                    out["protected"].append(Feature("polygon", [ring], name, {"protect_class": str(t.get("protect_class") or "")}))
    return out


def _grid(polys: list, res_m: float | None, elev=None) -> tuple:
    lat = np.array([p[0] for ring in polys for p in ring], dtype=float)
    lon = np.array([p[1] for ring in polys for p in ring], dtype=float)
    if lat.size < 3:
        raise SiteCheckError("The boundary has fewer than three corners.")
    lat0, lon0 = float((lat.min() + lat.max()) / 2), float((lon.min() + lon.max()) / 2)
    m_lon, m_lat = metres_per_degree(lat0)
    half_km = max((lat.max() - lat.min()) * m_lat, (lon.max() - lon.min()) * m_lon) / 2000.0 + MARGIN_KM
    if half_km > 60:
        raise SiteCheckError(f"The boundary spans about {2 * (half_km - MARGIN_KM):.0f} km: too large for a site check. Is it one site, "
                             "with latitude and longitude the right way round?")
    res = float(res_m or max(30.0, math.ceil(2 * half_km * 1000.0 / 600.0 / 10.0) * 10.0))
    return lat0, lon0, half_km, res


def area_km2(polys: list) -> float:
    """Area of the outlines (holes not read), on the ellipsoid's local metres."""
    total = 0.0
    for ring in polys:
        lat0 = float(np.mean([p[0] for p in ring]))
        m_lon, m_lat = metres_per_degree(lat0)
        x = np.array([p[1] for p in ring]) * m_lon
        y = np.array([p[0] for p in ring]) * m_lat
        total += 0.5 * abs(float(np.dot(x, np.roll(y, -1)) - np.dot(y, np.roll(x, -1))))
    return total / 1e6


def _wind(gwa_dir, grid: Grid, inside: np.ndarray, height_m: float) -> dict | None:
    from .flow import fields  # noqa: PLC0415
    layers = fields.find_gwa_layers(gwa_dir)
    if not layers:
        raise SiteCheckError(f"No Global Wind Atlas wind-speed files were found in {gwa_dir} (names like KEN_wind-speed_100m.tif).")
    h = min(layers, key=lambda v: abs(v - height_m))
    X, Y = grid.mesh()
    step = max(1, int(round(250.0 / grid.res)))                # the atlas's own grid is 250 m
    sel = np.zeros(grid.shape, bool)
    sel[::step, ::step] = True
    sel &= inside
    if not sel.any():
        sel = inside
    lat, lon = grid.to_latlon(X[sel], Y[sel])
    v = fields._gwa_layer(layers[h], np.asarray(lat), np.asarray(lon))    # noqa: SLF001
    v = v[np.isfinite(v)]
    if not v.size:
        return None
    return {"height_m": float(h), "mean_ms": float(v.mean()), "low_ms": float(np.percentile(v, 10)), "high_ms": float(np.percentile(v, 90)),
            "points": int(v.size)}


def check(boundary: list, grid: Grid, layers: dict | None, asked: bool, settings: dict | None = None, gwa_dir=None,
          wind_height_m: float = 100.0, confirmed: dict | None = None, terrain_known: bool = True, source: str = OSM_NAME) -> dict:
    """boundary: polygons, each [(lat, lon), ...]. layers: parse()'s result, or None when the map was not asked.
    confirmed: {layer key: {"state": "absent" or "present", "by", "date", "note"}}: what a person checked."""
    s = {**DEFAULTS, **{k: v for k, v in (settings or {}).items() if v is not None}}
    confirmed = confirmed or {}
    unknown_keys = set(confirmed) - {k for k, _ in LAYERS}
    if unknown_keys:
        raise SiteCheckError(f"A confirmation names {sorted(unknown_keys)[0]!r}; the topics are: {', '.join(k for k, _ in LAYERS)}.")
    cell = grid.res ** 2 / 1e6
    inside = np.zeros(grid.shape, bool)
    for ring in boundary:
        inside |= constraints.polygon_mask(grid, Feature("polygon", [list(ring)]))
    if not inside.any():
        raise SiteCheckError("The boundary encloses no area on the grid: is it a closed outline?")
    site_km2 = float(inside.sum() * cell)
    layers = layers or {k: [] for k, _ in LAYERS}
    X, Y = grid.mesh()
    half = float(grid.x[-1])
    asked_km2 = (2 * half / 1000.0) ** 2

    def xy(feats):
        pts = [grid.to_xy(*f.coords[0]) for f in feats]
        return np.array([[float(a), float(b)] for a, b in pts]) if pts else np.zeros((0, 2))

    def in_area(feats):                       # those within the area looked at (the boundary and its margin)
        keep = []
        for f in feats:
            pts = f.coords[0] if f.kind == "polygon" else f.coords
            px, py = grid.to_xy(np.array([p[0] for p in pts]), np.array([p[1] for p in pts]))
            if px.min() <= half and px.max() >= -half and py.min() <= half and py.max() >= -half:      # its extent meets the area
                keep.append(f)
        return keep

    L = {k: in_area(layers.get(k) or []) for k, _ in LAYERS}
    total_mapped = sum(len(v) for v in L.values())
    sparse = bool(asked and total_mapped / asked_km2 < SPARSE_PER_KM2)
    masks, counts_inside = {}, {}
    homes_xy = xy(L["homes"])
    masks["homes"] = constraints.near_points(grid, homes_xy, s["home_setback_m"]) if len(homes_xy) else np.zeros(grid.shape, bool)
    counts_inside["homes"] = int(sum(1 for a, b in homes_xy if grid.inside(a, b) and inside[grid.index(a, b)])) if len(homes_xy) else 0
    for key, setback in (("roads", s["road_setback_m"]), ("power_lines", s["line_setback_m"])):
        m = np.zeros(grid.shape, bool)
        for f in L[key]:
            m |= constraints.near_line(grid, f, setback)
        masks[key] = m
    m = np.zeros(grid.shape, bool)
    for f in L["protected"]:
        m |= constraints.polygon_mask(grid, f)
    masks["protected"] = constraints.grow(m, grid.res, s["protected_buffer_m"]) if s["protected_buffer_m"] > 0 and m.any() else m
    steep = (grid.slope_pct > s["slope_max_pct"]) if terrain_known else np.zeros(grid.shape, bool)
    rules = [("slope", f"Slope above {s['slope_max_pct']:g} %", steep),
             ("homes", f"Within {s['home_setback_m']:g} m of a mapped building", masks["homes"]),
             ("roads", f"Within {s['road_setback_m']:g} m of a main road", masks["roads"]),
             ("power_lines", f"Within {s['line_setback_m']:g} m of a power line", masks["power_lines"]),
             ("protected", "Inside a protected area" + (f" or within {s['protected_buffer_m']:g} m of one" if s["protected_buffer_m"] else ""),
              masks["protected"])]
    ruled = np.zeros(grid.shape, bool)
    steps = []
    for key, label, mask in rules:
        own = inside & mask
        new = own & ~ruled
        ruled |= own
        steps.append({"key": key, "rule": label, "alone_km2": round(float(own.sum() * cell), 3),
                      "added_km2": round(float(new.sum() * cell), 3)})        # added: land not already ruled out by a rule above
    excluded_km2 = float(ruled.sum() * cell)                                  # every cell once, however many rules cover it
    left_km2 = site_km2 - excluded_km2
    # evidence, one line a topic
    lines = []
    for key, topic in LAYERS:
        item = ev.mapped(topic, len(L[key]) if asked else None, source, asked, sparse, key,
                         f"the boundary and {MARGIN_KM:g} km round it")
        lines.append(ev.with_person(item, confirmed.get(key)))
    lines.append(ev.line("Slope", ev.PRESENT if terrain_known else ev.UNKNOWN, "SRTM terrain heights (30 m)" if terrain_known else "",
                         "the whole boundary" if terrain_known else "not asked", ev.MODERATE if terrain_known else ev.UNASSESSED,
                         f"{100 * float((inside & steep).sum()) / float(inside.sum()):.0f} % of the land is steeper than {s['slope_max_pct']:g} %."
                         if terrain_known else "No terrain heights were used: the slope is not known.", None, "slope"))
    wind = None
    if gwa_dir:
        wind = _wind(gwa_dir, grid, inside, wind_height_m)
    lines.append(ev.line("Wind", ev.PRESENT if wind else ev.UNKNOWN, "Global Wind Atlas (a model, not a measurement)" if wind else "",
                         "the whole boundary" if wind else "not asked", ev.LOW if wind else ev.UNASSESSED,
                         (f"{wind['mean_ms']:.1f} m/s at {wind['height_m']:g} m as the atlas models it; a mast may stand 15 % or more from it."
                          if wind else "No atlas files were given: the wind is not known."), None, "wind"))
    subs = xy(L["substations"])
    centre = np.array([float(X[inside].mean()), float(Y[inside].mean())])
    nearest_sub = float(np.hypot(*(subs - centre).T).min() / 1000.0) if len(subs) else None
    weak = [x["key"] for x in ev.weakest(lines)]
    cap = left_km2 * s["density_mw_km2"]
    return {
        "site_km2": round(site_km2, 3), "excluded_km2": round(excluded_km2, 3), "left_km2": round(left_km2, 3),
        "left_share_pct": round(100.0 * left_km2 / site_km2, 1), "steps": steps,
        "capacity": {"mw": round(cap, 0), "density_mw_km2": s["density_mw_km2"],
                     "assumptions": [f"{s['density_mw_km2']:g} MW for each km2 of land left (an assumption: turbine size and spacing change it)",
                                     "only the rules listed are applied, with the setbacks shown",
                                     "land the map does not show as taken is counted as free"]
                     + ([f"not yet known and so not applied: {', '.join(weak)}"] if weak else [])},
        "counts": {k: len(v) for k, v in L.items()}, "homes_inside": counts_inside["homes"],
        "nearest_substation_km": None if nearest_sub is None else round(nearest_sub, 1),
        "wind": wind, "evidence": lines, "evidence_counts": ev.counts(lines), "sparse": sparse, "asked": bool(asked),
        "settings": s, "credit": OSM_CREDIT if asked else "", "_inside": inside, "_ruled": ruled, "_layers": L,
    }


def geojson(boundary: list, layers: dict) -> dict:
    """The boundary and what was found, for a GIS program or the next tool."""
    feats = [{"type": "Feature", "properties": {"layer": "boundary"},
              "geometry": {"type": "Polygon", "coordinates": [[[p[1], p[0]] for p in ring] + ([[ring[0][1], ring[0][0]]] if ring[0] != ring[-1] else [])]}}
             for ring in boundary]
    for key, fs in (layers or {}).items():
        for f in fs:
            if f.kind == "point":
                g = {"type": "Point", "coordinates": [f.coords[0][1], f.coords[0][0]]}
            elif f.kind == "line":
                g = {"type": "LineString", "coordinates": [[p[1], p[0]] for p in f.coords]}
            else:
                g = {"type": "Polygon", "coordinates": [[[p[1], p[0]] for p in ring] for ring in f.coords]}
            feats.append({"type": "Feature", "properties": {"layer": key, "name": f.name, **f.props}, "geometry": g})
    return {"type": "FeatureCollection", "features": feats}


def draw(path, grid: Grid, res: dict, boundary: list, title: str = "Site check") -> None:
    import matplotlib  # noqa: PLC0415
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt  # noqa: PLC0415
    from matplotlib.colors import ListedColormap  # noqa: PLC0415
    fig, ax = plt.subplots(figsize=(8.4, 7.6), dpi=110)
    ext = [grid.x[0] / 1000, grid.x[-1] / 1000, grid.y[0] / 1000, grid.y[-1] / 1000]
    show = np.where(res["_inside"], np.where(res["_ruled"], 1.0, 2.0), np.nan)
    ax.imshow(show, origin="lower", extent=ext, cmap=ListedColormap(["#e7c9a0", "#a8d5a2"]), vmin=1, vmax=2, interpolation="nearest")
    L = res["_layers"]
    for f in L["protected"]:
        px, py = grid.to_xy(np.array([p[0] for p in f.coords[0]]), np.array([p[1] for p in f.coords[0]]))
        ax.fill(px / 1000, py / 1000, facecolor="none", edgecolor="#2b7a4b", hatch="///", lw=1)
    for key, colour, lw in (("roads", "#555555", 1.2), ("power_lines", "#b0413e", 1.2)):
        for f in L[key]:
            px, py = grid.to_xy(np.array([p[0] for p in f.coords]), np.array([p[1] for p in f.coords]))
            ax.plot(px / 1000, py / 1000, color=colour, lw=lw, ls="-" if key == "roads" else "--")
    for key, marker, colour, size in (("homes", "s", "#1f5fbf", 7), ("substations", "^", "#b0413e", 46)):
        if L[key]:
            px, py = grid.to_xy(np.array([f.coords[0][0] for f in L[key]]), np.array([f.coords[0][1] for f in L[key]]))
            ax.scatter(px / 1000, py / 1000, s=size, marker=marker, color=colour, zorder=4)
    for ring in boundary:
        px, py = grid.to_xy(np.array([p[0] for p in ring] + [ring[0][0]]), np.array([p[1] for p in ring] + [ring[0][1]]))
        ax.plot(px / 1000, py / 1000, color="#111", lw=1.8)
    handles = [plt.Rectangle((0, 0), 1, 1, color="#a8d5a2"), plt.Rectangle((0, 0), 1, 1, color="#e7c9a0"),
               plt.Line2D([], [], color="#111", lw=1.8), plt.Line2D([], [], color="#555", lw=1.2),
               plt.Line2D([], [], color="#b0413e", lw=1.2, ls="--"), plt.Line2D([], [], color="#1f5fbf", marker="s", ls=""),
               plt.Line2D([], [], color="#b0413e", marker="^", ls=""), plt.Rectangle((0, 0), 1, 1, fc="none", ec="#2b7a4b", hatch="///")]
    ax.legend(handles, ["Land left by the rules", "Ruled out", "Boundary", "Main road", "Power line", "Mapped building", "Substation",
                        "Protected area"], loc="upper left", fontsize=7.5, framealpha=0.9)
    ax.set_xlim(ext[0], ext[1])
    ax.set_ylim(ext[2], ext[3])
    ax.set_aspect("equal")
    ax.set_xlabel("km east of the centre of the boundary")
    ax.set_ylabel("km north of the centre of the boundary")
    ax.set_title(title, loc="left", fontsize=11, fontweight="bold")
    fig.text(0.01, 0.01, "Developer screening from public maps, Bohemian Renewables. Not an accredited or bankable assessment. "
             + (res.get("credit") or ""), fontsize=6.5, color="#555")
    fig.tight_layout(rect=(0, 0.02, 1, 1))
    fig.savefig(path)
    plt.close(fig)
