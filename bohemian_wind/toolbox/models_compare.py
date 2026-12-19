"""Compare two flow methods (or two settings of one) on a project's terrain and wind climate."""
from __future__ import annotations

from pathlib import Path

from . import Param, Tool, ToolError, common, register


def _example(folder: Path) -> dict:
    from datetime import date  # noqa: PLC0415

    from .. import demo  # noqa: PLC0415
    p = demo.open_or_create(folder / "Demo Ridge")
    for step in ("data", "longterm"):
        p.run(step, log=lambda m: None)
    return {"project": str(p.folder), "a": "linear", "b": "linear", "z0_b": 0.5}


def run(a: dict, out: Path, log) -> dict:
    from .. import models  # noqa: PLC0415
    from ..flow import compare as cmp  # noqa: PLC0415
    from ..flow import fields  # noqa: PLC0415
    from ..project import Project, ProjectError  # noqa: PLC0415
    try:
        p = Project.open(a["project"])
        clim = p.climate()
        m = p.s["map"]
        factor = p.speed_scale(clim)["scale"]
        alpha, _ = p.alpha(clim)
        offset, _ = p.vane_offset()
        grid = p.grid()
        height = float(a["height_m"] or m["height_m"])
        made = {}
        for side in ("a", "b"):
            eng = a[side]
            z0 = float(a[f"z0_{side}"] or m["z0_m"])
            key = (eng, z0)
            if key in made:
                continue
            model = models.get("flow", eng)
            ok, why = model.available() if model.available else (True, "")
            if not ok:
                raise ToolError(f"{model.name} cannot run here: {why}.")
            if eng == "cfd":
                p.ensure_cfd(grid, clim, offset, log)
            gwa = p.resolve(m.get("gwa_dir")) if eng == "atlas" else None
            if eng == "atlas" and not gwa:
                raise ToolError("The atlas pattern needs the project's folder of Global Wind Atlas files (step 3 settings).")
            log(f"{model.name} at {height:g} m ...")
            made[key] = fields.wind_field(grid, clim, height, eng, z0_m=z0, lt_factor=factor, alpha=alpha, gwa_dir=gwa,
                                          keep_half_m=float(m["half_km"]) * 1000.0, rotate_deg=offset, cfd_dir=p.folder / "cfd")
    except (ProjectError, fields.FlowError, models.ModelError) as e:
        raise ToolError(str(e)) from e
    ka, kb = (a["a"], float(a["z0_a"] or m["z0_m"])), (a["b"], float(a["z0_b"] or m["z0_m"]))
    fa, fb = made[ka], made[kb]
    name = lambda k: models.get("flow", k[0]).name + (f" (roughness {k[1]:g} m)" if ka[0] == kb[0] else "")  # noqa: E731
    pts = [{"name": q["id"], "x": q["x"], "y": q["y"]} for q in ((p.result("layout") or {}).get("positions") or [])]
    try:
        r = cmp.compare(fa, fb, [{"name": "Reference point (mast)", "x": 0.0, "y": 0.0}] + pts, name(ka), name(kb))
    except cmp.CompareError as e:
        raise ToolError(str(e)) from e
    cmp.difference_map(fa, r, out / "difference_map.png", pts)
    f = lambda v, d=2: "" if v is None else f"{v:.{d}f}"  # noqa: E731
    common.write_csv(out / "points.csv", ["point", "first_ms", "second_ms", "difference_ms", "difference_pct"],
                     [[q["name"], f(q["a"], 3), f(q["b"], 3), f(q["diff_ms"], 3), f(q["diff_pct"])] for q in r["points"]])
    same = ka == kb
    data = {k: v for k, v in r.items() if not k.startswith("_")}
    return {"headline": ("The same method with the same settings: no difference anywhere, as it must be." if same else
                         f"The two maps are within {cmp.AGREE_PCT:g} % of each other on {r['agree_share_pct']:g} % of the area, between "
                         f"{cmp.AGREE_PCT:g} and {cmp.LOOK_PCT:g} % apart on {r['review_share_pct']:g} % and more than {cmp.LOOK_PCT:g} % apart on "
                         f"{r['look_share_pct']:g} %. Agreement between two models is not accuracy against measurements."),
            "tiles": [{"k": "Close agreement", "v": f"{r['agree_share_pct']:g} %", "s": f"of the area, within {cmp.AGREE_PCT:g} %"},
                      {"k": "Review", "v": f"{r['review_share_pct']:g} %", "s": f"of the area, {cmp.AGREE_PCT:g} to {cmp.LOOK_PCT:g} % apart"},
                      {"k": "Investigate", "v": f"{r['look_share_pct']:g} %", "s": f"of the area, more than {cmp.LOOK_PCT:g} % apart"},
                      {"k": "Largest difference", "v": f"{r['max_abs_pct']:.1f} %", "s": f"{r['max_abs_ms']:.2f} m/s"},
                      {"k": "Mean wind, first / second", "v": f"{r['mean_a']:.2f} / {r['mean_b']:.2f} m/s", "s": f"at {height:g} m"},
                      {"k": "Not covered by both", "v": f"{r['blank_share_pct']:g} %", "s": "left blank"}],
            "tables": [{"title": f"At the points: {r['name_a']} against {r['name_b']}",
                        "head": ["Point", "First, m/s", "Second, m/s", "Difference, m/s", "Difference, %"],
                        "rows": [[q["name"], f(q["a"]), f(q["b"]) or "not covered", f(q["diff_ms"]), f(q["diff_pct"], 1)] for q in r["points"]],
                        "note": "Both maps are tied to the reference point, so they agree there by construction."}],
            "cautions": ([] if same else ["A difference shows where the methods part. It does not show which is right, and two maps that "
                                          "agree may both be wrong: only a measurement that neither map was tied to can tell.",
                                          f"The {cmp.AGREE_PCT:g} % and {cmp.LOOK_PCT:g} % bands are provisional screening choices, not values from a standard."]),
            "notes": list(dict.fromkeys(fa.notes + fb.notes))[:6],
            "images": [{"file": "difference_map.png", "alt": "Map of the difference between the two wind maps"}],
            "files": [{"file": "difference_map.png", "what": "The difference map"}, {"file": "points.csv", "what": "Both maps at the points"}],
            "models_used": [f"flow:{ka[0]}", f"flow:{kb[0]}"], "data": data}


def _engines() -> tuple:
    from ..flow import fields  # noqa: PLC0415
    return fields.engines()


register(Tool(
    "flow_compare", "Compare two wind maps", "Design",
    "Set two flow methods, or two settings of one, against each other on a project's terrain: where they agree and where they part.",
    [Param("project", "Project folder", "folder", required=True, help="A project whose mast data has been checked (step 1)."),
     Param("a", "First method", "choice", default="linear", choices=_engines()),
     Param("b", "Second method", "choice", default="linear", choices=_engines()),
     Param("height_m", "Height above ground", "number", unit="m", low=10, high=300, help="Default: the project's map height."),
     Param("z0_a", "Roughness length for the first", "number", unit="m", low=0.0002, high=2.0, advanced=True),
     Param("z0_b", "Roughness length for the second", "number", unit="m", low=0.0002, high=2.0, advanced=True)],
    run, gives="A difference map, the share of the area where the two agree, and both maps at the turbines.", example=_example))


# ---------- a second wake engine beside the first ----------

def _wake_example(folder: Path) -> dict:
    from datetime import date  # noqa: PLC0415

    from .. import demo  # noqa: PLC0415
    p = demo.open_or_create(folder / "Demo Ridge")
    for step in ("data", "longterm", "map", "layout"):
        p.run(step, log=lambda m: None)
    return {"project": str(p.folder)}


def run_wake(a: dict, out: Path, log) -> dict:
    import numpy as np  # noqa: PLC0415

    from .. import climate as _climate  # noqa: PLC0415
    from .. import models  # noqa: PLC0415
    from ..energy import EnergyError, floris_engine, wakes  # noqa: PLC0415
    from ..energy.turbine import Turbine, generic_model  # noqa: PLC0415
    from ..project import Project, ProjectError  # noqa: PLC0415
    try:
        p = Project.open(a["project"])
        lay = p.result("layout")
        if not lay:
            raise ToolError("This project has no layout yet: place the turbines first (step 4).")
        clim = p.climate()
        scale = p.speed_scale(clim)["scale"]
        alpha, _ = p.alpha(clim)
    except ProjectError as e:
        raise ToolError(str(e)) from e
    t = lay["turbine"]
    turbine = Turbine(t["name"], t["rated_kw"], t["rotor_m"], t["hub_m"])
    wt = generic_model(turbine, float(lay.get("rho_hub") or 1.225), float(lay["ti"]))
    centres, f, A, k = _climate.at_height(clim, turbine.hub_m, alpha=alpha, factor=scale)
    x = np.array([q["x"] for q in lay["positions"]], float)
    y = np.array([q["y"] for q in lay["positions"]], float)
    ids = [q["id"] for q in lay["positions"]]
    first = a["first"] or lay["wake_model"]
    second = a["second"]
    for key in (first, second):
        m = models.get("wake", key)
        ok, why = m.available() if m.available else (True, "")
        if not ok:
            raise ToolError(f"{m.name} cannot run here: {why}.")

    def sim(key):
        log(f"{models.get('wake', key).name} ...")
        try:
            if key in floris_engine.FLORIS_MODELS:
                return floris_engine.simulate(wt, turbine.hub_m, turbine.rotor_m, x, y, centres, f, A, k, float(lay["ti"]), key)
            site = wakes.site_for(np.ones((len(x), len(centres))), centres, f, A, k, float(lay["ti"]))
            return wakes.simulate(site, wt, x, y, key)
        except EnergyError as e:
            raise ToolError(str(e)) from e
    (g1, n1), (g2, n2) = sim(first), sim(second)
    loss = lambda g, n: 100.0 * (1.0 - n / g)  # noqa: E731
    rows = [[i, f"{loss(a1, b1):.2f}", f"{loss(a2, b2):.2f}", f"{loss(a2, b2) - loss(a1, b1):+.2f}", f"{b1:.0f}", f"{b2:.0f}"]
            for i, a1, b1, a2, b2 in zip(ids, g1, n1, g2, n2)]
    common.write_csv(out / "wake_by_turbine.csv", ["turbine", "wake_loss_first_pct", "wake_loss_second_pct", "difference_points",
                                                   "after_wake_first_mwh", "after_wake_second_mwh"], rows)
    l1, l2 = float(loss(g1.sum(), n1.sum())), float(loss(g2.sum(), n2.sum()))
    n_first, n_second = models.get("wake", first).name, models.get("wake", second).name
    worst = int(np.argmax(np.abs(loss(g2, n2) - loss(g1, n1))))
    return {"headline": f"Wake loss {l1:.2f} % with the first model and {l2:.2f} % with the second, on the same wind and layout.",
            "tiles": [{"k": "Wake loss, first", "v": f"{l1:.2f} %", "s": n_first},
                      {"k": "Wake loss, second", "v": f"{l2:.2f} %", "s": n_second},
                      {"k": "Difference", "v": f"{l2 - l1:+.2f} points", "s": "second minus first"},
                      {"k": "Gross energy, first / second", "v": f"{g1.sum() / 1000:.1f} / {g2.sum() / 1000:.1f} GWh",
                       "s": "the two engines read the same wind and curve"},
                      {"k": "Turbine they part most on", "v": ids[worst], "s": f"{rows[worst][3]} points"}],
            "tables": [{"title": "Turbine by turbine", "head": ["Turbine", "Wake loss first, %", "Wake loss second, %", "Difference, points",
                                                                 "After wakes first, MWh", "After wakes second, MWh"], "rows": rows,
                        "note": "Both engines were given the reference point's wind at every turbine (no terrain speed-up), the same "
                                "generic curve and the same turbulence, so the figures differ from step 4's, which gives each turbine its own wind."}],
            "cautions": ["Two wake models agreeing does not prove either. The spread between them is a measure of what is not known "
                         "about the wake loss of this layout."],
            "notes": [f"Step 4's own result ({lay['wake_model_name']}, each turbine in its own wind): wake loss {lay['wake_loss_pct']:.2f} %."],
            "files": [{"file": "wake_by_turbine.csv", "what": "Every turbine under both models"}],
            "models_used": [f"wake:{first}", f"wake:{second}"],
            "data": {"first": first, "second": second, "wake_loss_first_pct": l1, "wake_loss_second_pct": l2,
                     "gross_first_gwh": float(g1.sum() / 1000), "gross_second_gwh": float(g2.sum() / 1000),
                     "turbines": [{"id": i, "first_pct": float(loss(a1, b1)), "second_pct": float(loss(a2, b2))}
                                  for i, a1, b1, a2, b2 in zip(ids, g1, n1, g2, n2)]}}


def _wake_keys() -> tuple:
    from .. import models  # noqa: PLC0415
    return tuple(models.keys("wake"))


register(Tool(
    "wake_compare", "Compare two wake models", "Design",
    "A second opinion on a layout's wake loss: two wake models, or two engines (PyWake and FLORIS), on the same wind and layout.",
    [Param("project", "Project folder", "folder", required=True, help="A project with a layout (step 4)."),
     Param("first", "First wake model", "choice", choices=_wake_keys(), help="Default: the one the layout was made with."),
     Param("second", "Second wake model", "choice", default="floris_gauss", choices=_wake_keys())],
    run_wake, gives="The wake loss under both models, turbine by turbine, and where they part most.", label="Experimental",
    example=_wake_example))
