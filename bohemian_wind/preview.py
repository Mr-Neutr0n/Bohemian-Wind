"""A quick look at what moving turbines does to the energy, while the full calculation has not been run.

The preview never stands in for a result. It takes the last completed layout run as its anchor and asks one question:
by what factor does each turbine's energy change when the turbines stand where they are now dragged to? The factor
comes from the wind map already computed (the free wind at the new place) and a simple top-hat wake after Jensen
(1983), sector by sector. The completed run's own figure for each turbine is then multiplied by that factor, so
turbines left where they were show exactly what the completed run gave.

It is fast because it reads what is already on disk and does a little arithmetic; it is rough because the wake is
the simplest there is and because one thrust value is used for each sector. It is marked Preliminary wherever it is
shown, it is never saved as a result, and no report, export or decision record reads it. Only a completed run of
step 4 replaces it.

[COMPLIANCE] A preview is a screening aid for moving turbines about. It is not an energy estimate.
"""
from __future__ import annotations

import math
import time

import numpy as np

from . import models as _models

WAKE_K = 0.075                  # wake spread of the top-hat model, as in the program's Jensen option
SUB = (-0.4, -0.2, 0.0, 0.2, 0.4)   # directions looked at inside each sector, in sector widths
MIN_SPACING_D = 2.0             # closer than this many rotor diameters: said as a warning, not refused
METHOD = ("The last completed run's figure for each turbine, multiplied by the change a simple top-hat wake model "
          "(Jensen 1983, k = 0.075) and the existing wind map give between the old and the new positions.")


class PreviewError(ValueError):
    pass


class Context:
    """What a preview needs from the project, read once for a completed layout run and kept while it stands."""

    def __init__(self, project):
        from .energy import assess, budget  # noqa: PLC0415
        from .energy.turbine import air_density, generic_model  # noqa: PLC0415
        from . import climate as _climate  # noqa: PLC0415
        lay = project.result("layout")
        if not lay or not lay.get("positions"):
            raise PreviewError("There is no completed layout yet: run step 4 first, then move its turbines.")
        self.at = lay.get("at") or ""
        self.folder = str(project.folder)
        turbine = project.turbine()
        clim = project.climate()
        wf = project.wind_field(turbine.hub_m)
        grid = self.grid = wf.grid
        self.buildable = None                       # the last run's buildable area on this grid, when it is there
        try:
            m = np.load(project.folder / "layout" / "buildable.npz")["mask"]
            if m.shape == grid.shape:
                self.buildable = m.astype(bool)
        except (OSError, KeyError, ValueError):
            self.buildable = None
        site = project.site()
        elev = site.get("elevation_m") if site.get("elevation_m") is not None else float(grid.sample(0.0, 0.0))
        d = clim.get("density") or {}
        rho, _ = air_density(elev, turbine.hub_m, d.get("mean"), d.get("sensor_height_m"),
                             reference=(project.result("longterm") or {}).get("reference_air"))
        scale = project.speed_scale(clim)["scale"]
        alpha, _ = project.alpha(clim)
        _, f, A, k = _climate.at_height(clim, turbine.hub_m, alpha=alpha, factor=scale)
        ti = float((clim.get("ti") or {}).get("mean_above_3") or 0.12)
        wt = generic_model(turbine, rho, ti)
        self.tables = assess.sector_energy_tables(wt, f, A, k)
        self.s_grid = assess.S_GRID
        self.centres = np.asarray(wf.centres, dtype=float)
        self.ratio = wf.ratio
        self.dens = assess.density_factor(grid.elev, float(grid.sample(0.0, 0.0)))
        self.rotor = float(turbine.rotor_m)
        self.rated_mw = float(turbine.rated_kw) / 1000.0
        mean_speed = np.asarray(A, dtype=float) * np.array([math.gamma(1.0 + 1.0 / max(float(kk), 0.5)) for kk in k])
        ct = np.clip(np.asarray(wt.ct(np.clip(mean_speed, 3.0, 25.0)), dtype=float), 0.05, 0.95)
        self.deficit0 = 1.0 - np.sqrt(1.0 - ct)                    # per sector, right behind the rotor
        self.other = float(budget.loss_factor(project.s["layout"].get("losses")))
        self.wake_name = lay.get("wake_model_name") or lay.get("wake_model") or ""
        self.base = [{"id": q["id"], "lat": float(q["lat"]), "lon": float(q["lon"]), "p50_mwh": float(q["p50_mwh"]),
                      "wake_loss_pct": float(q.get("wake_loss_pct") or 0.0)} for q in lay["positions"]]
        bx, by = grid.to_xy(np.array([q["lat"] for q in self.base]), np.array([q["lon"] for q in self.base]))
        self.bx, self.by = np.asarray(bx, dtype=float), np.asarray(by, dtype=float)
        self.base_gross, self.base_net = self.simple(self.bx, self.by)
        self.total_gwh = float(sum(q["p50_mwh"] for q in self.base)) / 1000.0

    def simple(self, x, y) -> tuple:
        """(free, after wakes): relative energy of each turbine at x, y by the simple model. Only ratios of these
        between two sets of positions are used."""
        x, y = np.asarray(x, dtype=float), np.asarray(y, dtype=float)
        n, n_sec = len(x), len(self.centres)
        dens = np.asarray(self.grid.sample(x, y, self.dens), dtype=float)
        ratio = np.stack([np.asarray(self.grid.sample(x, y, self.ratio[i]), dtype=float) for i in range(n_sec)], axis=0) * dens[None, :]
        free = np.zeros(n)
        net = np.zeros(n)
        width = 360.0 / n_sec
        dx, dy = x[None, :] - x[:, None], y[None, :] - y[:, None]            # [upstream i, downstream j]
        R = self.rotor / 2.0
        for s in range(n_sec):
            free += np.interp(ratio[s], self.s_grid, self.tables[s])
            part = np.zeros(n)
            for off in SUB:
                th = math.radians(self.centres[s] + off * width)
                ux, uy = -math.sin(th), -math.cos(th)                        # the way the wind blows
                down = dx * ux + dy * uy
                cross = np.abs(dx * uy - dy * ux)
                rw = R + WAKE_K * np.maximum(down, 0.0)
                cover = np.clip((rw + R - cross) / (2.0 * R), 0.0, 1.0)      # how much of the rotor stands in the wake
                d = np.where(down > 1.0, self.deficit0[s] / (1.0 + WAKE_K * np.maximum(down, 0.0) / R) ** 2 * cover, 0.0)
                total = np.sqrt((d ** 2).sum(axis=0))                        # every upstream turbine, on each one
                part += np.interp(ratio[s] * (1.0 - np.clip(total, 0.0, 0.9)), self.s_grid, self.tables[s])
            net += part / len(SUB)
        return free, net


def estimate(ctx: Context, turbines: list) -> dict:
    """turbines: [{"id", "lat", "lon"}] as they stand now; a turbine of the completed layout that is not sent has been
    removed: it yields nothing and casts no wake. The preliminary figures, what moved and what was removed."""
    t0 = time.perf_counter()
    by_id = {q["id"]: i for i, q in enumerate(ctx.base)}
    sent = {str(t.get("id")) for t in turbines or []}
    if not sent or not sent <= set(by_id) or len(sent) != len(turbines):
        raise PreviewError("The turbines sent do not match the completed layout: reload the map.")
    keep = np.array([q["id"] in sent for q in ctx.base])              # a turbine left out has been removed
    lat = np.array([q["lat"] for q in ctx.base], dtype=float)
    lon = np.array([q["lon"] for q in ctx.base], dtype=float)
    for t in turbines:
        try:
            lat[by_id[str(t["id"])]], lon[by_id[str(t["id"])]] = float(t["lat"]), float(t["lon"])
        except (KeyError, TypeError, ValueError):
            raise PreviewError(f"The position of {t.get('id')} is not a latitude and longitude.") from None
    x, y = ctx.grid.to_xy(lat, lon)
    x, y = np.asarray(x, dtype=float), np.asarray(y, dtype=float)
    moved_m = np.hypot(x - ctx.bx, y - ctx.by)
    inside = np.asarray(ctx.grid.inside(x, y), dtype=bool)
    warnings = []
    if not inside.all():
        out = [ctx.base[i]["id"] for i in np.flatnonzero(~inside)]
        warnings.append(f"{', '.join(out)} {'is' if len(out) == 1 else 'are'} beyond the edge of the wind map: no preview for "
                        f"{'it' if len(out) == 1 else 'them'}, and step 4 would refuse the position.")
    moved_m = np.where(keep, moved_m, 0.0)
    ruled_out = []
    if ctx.buildable is not None:                       # a moved turbine on land the last run's rules left out
        r_, c_ = ctx.grid.index(x, y)
        on = ctx.buildable[r_, c_]
        ruled_out = [ctx.base[i]["id"] for i in range(len(ctx.base)) if keep[i] and inside[i] and moved_m[i] >= 1.0 and not on[i]]
        if ruled_out:
            warnings.append(f"{', '.join(ruled_out)} now {'stands' if len(ruled_out) == 1 else 'stand'} on land the siting rules of the "
                            "last run leave out (an excluded area, a setback, steep ground or outside the boundary). Step 4 keeps "
                            "a given position there, with a warning.")
    inside = inside | ~keep                                                 # a removed turbine needs no place on the map
    xs, ys = np.where(inside, x, ctx.bx), np.where(inside, y, ctx.by)
    factor = np.ones(len(ctx.base))
    if moved_m.max() >= 1.0 or not keep.all():                              # nothing moved or removed: exactly the completed run
        _, net = ctx.simple(xs[keep], ys[keep])
        base = ctx.base_net[keep]
        factor[keep] = np.where(base > 0, net / np.where(base > 0, base, 1.0), 1.0)
    rows, total = [], 0.0
    for i, q in enumerate(ctx.base):
        if not keep[i]:
            rows.append({"id": q["id"], "lat": float(lat[i]), "lon": float(lon[i]), "moved_m": 0, "removed": True,
                         "preliminary_mwh": 0.0, "completed_mwh": round(q["p50_mwh"], 1), "change_mwh": round(-q["p50_mwh"], 1)})
            continue
        ok = bool(inside[i])
        v = q["p50_mwh"] * float(factor[i]) if ok else None
        total += v or 0.0
        rows.append({"id": q["id"], "lat": float(lat[i]), "lon": float(lon[i]), "moved_m": round(float(moved_m[i])),
                     "preliminary_mwh": None if v is None else round(v, 1), "completed_mwh": round(q["p50_mwh"], 1),
                     "change_mwh": None if v is None else round(v - q["p50_mwh"], 1)})
    kx, ky, kid = x[keep], y[keep], [q["id"] for q, k in zip(ctx.base, keep) if k]
    n = len(kx)
    if n > 1:
        dist = np.hypot(kx[:, None] - kx[None, :], ky[:, None] - ky[None, :]) + np.eye(n) * 1e9
        i, j = np.unravel_index(int(np.argmin(dist)), dist.shape)
        if dist[i, j] < MIN_SPACING_D * ctx.rotor:
            warnings.append(f"{kid[i]} and {kid[j]} stand {dist[i, j]:.0f} m apart, under "
                            f"{MIN_SPACING_D:g} rotor diameters ({MIN_SPACING_D * ctx.rotor:.0f} m).")
    moved = [r for r in rows if r["moved_m"] >= 1]
    complete = bool(inside.all())
    return {"preliminary": True, "based_on_run": ctx.at, "turbines": rows, "moved": [r["id"] for r in moved],
            "removed": [r["id"] for r in rows if r.get("removed")],
            "total_gwh": round(total / 1000.0, 2) if complete else None, "completed_gwh": round(ctx.total_gwh, 2),
            "change_gwh": round(total / 1000.0 - ctx.total_gwh, 2) if complete else None,
            "capacity_mw": round(n * ctx.rated_mw, 1), "turbines_left": n, "warnings": warnings, "method": METHOD,
            "completed_wake_model": ctx.wake_name,
            "out_of_date_for_draft": ["energy", "wakes", "noise", "shadow flicker", "lengths", "cost", "permitting pack"],
            "ruled_out": ruled_out,
            "not_checked": ("A moved turbine is checked against the buildable area of the last completed run (zones, setbacks, "
                            "slope, boundary); rules changed since then are not checked." if ctx.buildable is not None else
                            "Zones, setbacks and the boundary are not checked by the preview: the full run applies them."),
            "ms": round(1000.0 * (time.perf_counter() - t0), 1)}


_models.register(_models.Model(
    key="jensen_ratio", family="preview", name="Preview by ratio with a top-hat wake",
    method=METHOD, inputs="A completed layout run, its wind map and the turbines' new positions.",
    assumptions="One thrust value for each sector; top-hat wakes with k = 0.075 added in quadrature; other losses unchanged; "
                "zones, setbacks and the boundary not applied.",
    computing="Milliseconds on an ordinary laptop.", licence="Apache-2.0 (this program)", source="bohemian_wind/preview.py",
    label="Experimental", evidence="Unmoved turbines give the completed run's figures exactly; a turbine moved into another's "
                                   "wake loses energy and one moved out gains (the program's tests). Not compared with measurements.",
    default=False))
