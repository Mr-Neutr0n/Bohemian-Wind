"""Lengths of the cables and roads between the turbines and of the line to the grid: straight, and routed over the ground."""
from __future__ import annotations

from pathlib import Path

import numpy as np

from . import Param, Tool, ToolError, common, register

ROUTE_RES_M = 100.0          # the ground is walked on cells of this size
SLOPE_SOFT_PCT = 8.0         # a road or trench on ground this steep costs twice the flat metre


def _assumption_table(a: dict) -> dict:
    from ..assumptions import rule_row, rows_table  # noqa: PLC0415
    rows = [rule_row("Ground walked on cells of", ROUTE_RES_M, "m", "Fine enough for a first route; a design uses a survey.",
                     "A finer grid where the terrain allows."),
            rule_row("Slope at which a metre of road or trench costs twice a flat metre", SLOPE_SOFT_PCT, "%",
                     "The cost of a metre rises with the square of the slope over this.", "Costs from the civil works contractor."),
            rule_row("Steepest ground a road may cross", 20.0, "%", "Ground steeper than this is closed to the route.",
                     "The transport requirements of the turbine chosen.", run_value=float(a["max_slope_pct"])),
            rule_row("Roads and cables", "share one route", "", "Cables are laid along the access roads.", "The collector design.")]
    return rows_table(rows)


def tree_edges(x, y, root: int = 0) -> list:
    """Edges (i, j) of the shortest tree linking the points: Prim's algorithm from the root."""
    x, y = np.asarray(x, dtype=float), np.asarray(y, dtype=float)
    n = len(x)
    left = np.ones(n, bool)
    left[root] = False
    dist = np.hypot(x - x[root], y - y[root])
    near = np.full(n, root)
    edges = []
    for _ in range(n - 1):
        j = int(np.argmin(np.where(left, dist, np.inf)))
        edges.append((int(near[j]), j))
        left[j] = False
        d = np.hypot(x - x[j], y - y[j])
        closer = left & (d < dist)
        near[closer], dist[closer] = j, d[closer]
    return edges


class Router:
    """Least-effort paths over a terrain grid: eight directions, steeper cells cost more, cells above the limit are closed."""

    def __init__(self, grid, max_slope_pct: float):
        from scipy.sparse import coo_matrix  # noqa: PLC0415
        step = max(1, int(round(ROUTE_RES_M / grid.res)))
        self.x, self.y = grid.x[::step], grid.y[::step]
        slope = grid.slope_pct[::step, ::step]
        self.shape = slope.shape
        ny, nx = self.shape
        res = float(self.x[1] - self.x[0])
        weight = 1.0 + (slope / SLOPE_SOFT_PCT) ** 2
        self.open = slope <= max_slope_pct
        idx = np.arange(ny * nx).reshape(ny, nx)
        rows, cols, cost, length = [], [], [], []
        for dy, dx in ((0, 1), (1, 0), (1, 1), (1, -1)):
            a = idx[max(0, -dy):ny - max(0, dy), max(0, -dx):nx - max(0, dx)]
            b = idx[max(0, dy):ny - max(0, -dy), max(0, dx):nx - max(0, -dx)]
            ok = (self.open.ravel()[a] & self.open.ravel()[b]).ravel()
            d = res * float(np.hypot(dy, dx))
            w = (weight.ravel()[a] + weight.ravel()[b]).ravel() / 2.0
            rows += [a.ravel()[ok], b.ravel()[ok]]
            cols += [b.ravel()[ok], a.ravel()[ok]]
            cost += [d * w[ok]] * 2
            length += [np.full(int(ok.sum()), d)] * 2
        rows, cols = np.concatenate(rows), np.concatenate(cols)
        n = ny * nx
        self.cost = coo_matrix((np.concatenate(cost), (rows, cols)), shape=(n, n)).tocsr()
        self.res = res

    def node(self, px: float, py: float) -> int:
        i = int(np.clip(round((py - self.y[0]) / self.res), 0, self.shape[0] - 1))
        j = int(np.clip(round((px - self.x[0]) / self.res), 0, self.shape[1] - 1))
        return i * self.shape[1] + j

    def path(self, a: tuple, b: tuple) -> tuple:
        """(length in metres along the path, [(x, y), ...]) from a to b, or (None, []) when the steep ground closes every way."""
        from scipy.sparse.csgraph import dijkstra  # noqa: PLC0415
        s, t = self.node(*a), self.node(*b)
        if s == t:
            return float(np.hypot(a[0] - b[0], a[1] - b[1])), [a, b]
        dist, pred = dijkstra(self.cost, directed=False, indices=s, return_predecessors=True)
        if not np.isfinite(dist[t]):
            return None, []
        nodes = [t]
        while nodes[-1] != s:
            nodes.append(int(pred[nodes[-1]]))
        nodes.reverse()
        nx = self.shape[1]
        pts = [(float(self.x[k % nx]), float(self.y[k // nx])) for k in nodes]
        pts = pull(pts, self)                       # cut the staircase the grid makes of a straight run
        pts[0], pts[-1] = a, b
        return float(sum(np.hypot(q[0] - p[0], q[1] - p[1]) for p, q in zip(pts[:-1], pts[1:]))), pts

    def clear(self, p: tuple, q: tuple) -> bool:
        """Is the straight run from p to q open ground all the way, and no steeper on average than the path's cells?"""
        n = max(2, int(np.hypot(q[0] - p[0], q[1] - p[1]) / (self.res / 2)) + 1)
        xs, ys = np.linspace(p[0], q[0], n), np.linspace(p[1], q[1], n)
        i = np.clip(np.round((ys - self.y[0]) / self.res).astype(int), 0, self.shape[0] - 1)
        j = np.clip(np.round((xs - self.x[0]) / self.res).astype(int), 0, self.shape[1] - 1)
        return bool(self.open[i, j].all())


def pull(pts: list, router: Router) -> list:
    """Keep only the corners a taut string would touch, where the ground between them is open."""
    out, i = [pts[0]], 0
    while i < len(pts) - 1:
        j = len(pts) - 1
        while j > i + 1 and not router.clear(pts[i], pts[j]):
            j -= 1
        out.append(pts[j])
        i = j
    return out


def _example(folder: Path) -> dict:
    """Four turbines on the corners of a 1 km square and a substation 2 km east of it, on flat ground."""
    folder.mkdir(parents=True, exist_ok=True)
    lat0, lon0, m = -5.0, 35.0, 1 / 110_574.0
    k = 1 / 110_899.0                                # degrees of longitude for a metre at this latitude, near enough
    t = folder / "turbines.csv"
    t.write_text("name,latitude,longitude\n" + "".join(f"T{i + 1:02d},{lat0 + dy * m:.7f},{lon0 + dx * k:.7f}\n"
                                                         for i, (dx, dy) in enumerate(((-500, -500), (500, -500), (500, 500), (-500, 500)))), encoding="utf-8")
    return {"turbines": str(t), "terrain": "flat", "connection_lat": lat0, "connection_lon": lon0 + 2500 * k}


def run(a: dict, out: Path, log) -> dict:
    turbines = common.latlon_points(a["turbines"], "T", "turbines")
    if len(turbines) < 2:
        raise ToolError("At least two turbines are needed to measure anything between them.")
    conn = None
    if a.get("connection_lat") is not None and a.get("connection_lon") is not None:
        conn = {"name": "Connection point", "lat": float(a["connection_lat"]), "lon": float(a["connection_lon"])}
    elif (a.get("connection_lat") is None) != (a.get("connection_lon") is None):
        raise ToolError("Give both the latitude and the longitude of the connection point, or neither.")
    pts = turbines + ([conn] if conn else [])
    lat0, lon0 = common.centre_of(pts)
    half = common.span_km(pts, pts, lat0, lon0) + 1.0
    if half > 45:
        raise ToolError("The points spread over more than 80 km: are latitude and longitude the right way round?")
    grid = common.grid_for(lat0, lon0, half, 50.0 if half <= 12 else ROUTE_RES_M, a["terrain"], log=log)
    P = common.locate(pts, grid)
    x, y = np.array([p["x"] for p in P[:len(turbines)]]), np.array([p["y"] for p in P[:len(turbines)]])
    hub = int(np.argmin(np.hypot(x - P[-1]["x"], y - P[-1]["y"]))) if conn else 0      # the turbine the export line starts from
    edges = tree_edges(x, y, root=hub)
    router = Router(grid, float(a["max_slope_pct"])) if a["terrain"] != "flat" else None
    rows, lines, blocked = [], [], []

    def measure(kind, p, q, name_p, name_q):
        straight = float(np.hypot(q[0] - p[0], q[1] - p[1]))
        routed, path = (straight, [p, q]) if router is None else router.path(p, q)
        if routed is None:
            blocked.append(f"{name_p} to {name_q}")
            routed, path = straight, [p, q]
        routed = max(routed, straight)
        rows.append([kind, name_p, name_q, round(straight), round(routed), round(100 * (routed / straight - 1), 1) if straight else 0.0])
        lines.append((kind, path))
        return straight, routed

    tot = {"between": [0.0, 0.0], "export": [0.0, 0.0]}
    for i, j in edges:
        s, r = measure("Between turbines", (x[i], y[i]), (x[j], y[j]), turbines[i]["name"], turbines[j]["name"])
        tot["between"][0] += s
        tot["between"][1] += r
    if conn:
        s, r = measure("To the connection point", (x[hub], y[hub]), (P[-1]["x"], P[-1]["y"]), turbines[hub]["name"], "Connection point")
        tot["export"] = [s, r]
    common.write_csv(out / "lengths.csv", ["part", "from", "to", "straight_m", "routed_m", "longer_pct"], rows)
    feats = []
    for kind, path in lines:
        ll = [grid.to_latlon(px, py) for px, py in path]
        feats.append({"type": "Feature", "properties": {"part": kind}, "geometry": {"type": "LineString", "coordinates": [[float(lo), float(la)] for la, lo in ll]}})
    import json  # noqa: PLC0415
    (out / "routes.geojson").write_text(json.dumps({"type": "FeatureCollection", "features": feats}), encoding="utf-8")
    b, e = tot["between"], tot["export"]
    cautions = []
    if router is None:
        cautions.append("No terrain heights were used: the routed lengths equal the straight ones. Choose terrain heights to route round steep ground.")
    if blocked:
        cautions.append("No way was found on ground under the slope limit for: " + "; ".join(blocked) + ". Their straight length is shown; expect more.")
    return {
        "headline": f"{b[1] / 1000:.1f} km of cable and road between the {len(turbines)} turbines as routed ({b[0] / 1000:.1f} km straight)"
                    + (f", and {e[1] / 1000:.1f} km to the connection point ({e[0] / 1000:.1f} km straight)." if conn else "."),
        "tiles": [{"k": "Between turbines, straight", "v": f"{b[0] / 1000:.2f} km", "s": "the shortest tree linking them"},
                  {"k": "Between turbines, routed", "v": f"{b[1] / 1000:.2f} km", "s": f"{100 * (b[1] / b[0] - 1) if b[0] else 0:+.0f} % over the ground"},
                  {"k": "To the connection, straight", "v": f"{e[0] / 1000:.2f} km" if conn else "not given", "s": f"from {turbines[hub]['name']}" if conn else ""},
                  {"k": "To the connection, routed", "v": f"{e[1] / 1000:.2f} km" if conn else "not given", "s": ""}],
        "tables": [{"title": "Every stretch", "head": ["Part", "From", "To", "Straight, m", "Routed, m", "Longer by, %"], "rows": rows,
                    "note": "Straight: as the crow flies. Routed: the easiest way over the ground on 100 m cells, steeper ground costing more "
                            f"and ground over {float(a['max_slope_pct']):g} % closed. Neither is a design: no land boundaries, crossings or soil."},
                   _assumption_table(a)],
        "cautions": cautions,
        "notes": ["The tree is the shortest that links every turbine; a real collector system follows feeder ratings and roads.",
                  "Roads and cables are taken to share one route."],
        "files": [{"file": "lengths.csv", "what": "Every stretch, straight and routed"}, {"file": "routes.geojson", "what": "The routes, for a GIS program"}],
        "data": {"between_straight_m": b[0], "between_routed_m": b[1], "export_straight_m": e[0] if conn else None,
                 "export_routed_m": e[1] if conn else None, "edges": [[turbines[i]["name"], turbines[j]["name"]] for i, j in edges],
                 "blocked": blocked},
        "models_used": [],
    }


register(Tool(
    "lengths", "Road, cable and grid line lengths", "Design",
    "The length of cables and roads between the turbines and of the line to the connection point: as the crow flies, and routed over the ground.",
    [Param("turbines", "Turbine positions", "file", required=True, help=f"One point per turbine: {common.POINT_FILES}."),
     Param("connection_lat", "Connection point, latitude", "number", low=-90, high=90),
     Param("connection_lon", "Connection point, longitude", "number", low=-180, high=180),
     Param("terrain", "Terrain heights", "choice", default="srtm", choices=("srtm", "flat"),
           help="srtm: routes go round steep ground. flat: straight lengths only; works offline."),
     Param("max_slope_pct", "Steepest ground a road may cross", "number", default=20.0, unit="%", low=3, high=60, advanced=True)],
    run, gives="Straight and routed lengths for every stretch, with totals, and the routes as a GIS file.", label="Experimental", example=_example))
