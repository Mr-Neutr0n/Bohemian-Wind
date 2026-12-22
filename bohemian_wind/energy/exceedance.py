"""Whether a layout's P75, P90 and energy uncertainty may be given. Decided by Danson Mugambi, 22 December 2026.

Over complex terrain the program's energy uncertainty comes out far too small. It carries the wind's uncertainty at
the turbines into the energy by the effect of one per cent more wind on the layout's energy, and where the modelled
wind keeps the turbines near full power that effect is close to nought: a turbine with 81 % on its wind can show 8 %
on its energy. So where one turbine or more is flagged as complex terrain (the test that prints the "Complex terrain"
warning, for every wind map method, the program's own CFD run included: it has not been checked against a second mast
on steep ground) the program gives no P75, no P90 and no energy uncertainty, and says "needs an independent flow
study" in their place. The P50 stays, with its caution, and so does the wind speed uncertainty at each turbine: it is
the reason there is no P90.

One function decides (held_back). Everything that shows, writes or answers with these figures asks it, and the figures
are taken out when a result is read as well as when it is written: a project or a kept layout from before this rule
shows no old P90, and goes no more out of date than it was. A result too old to hold the flag shows none either, and
asks for a new run. energy.assess.design itself calculates as before.

A site without a mast is another case: nobody measured its wind, so it has a range and never a P90 (project.py).
"""
from __future__ import annotations

COMPLEX, OLD = "complex", "old"
INSTEAD = "needs an independent flow study"
INSTEAD_OLD = "run Layout and energy again"
KEEP = ("p50", "iav_speed_pct", "by_position")          # what stays of the uncertainty: none of it gives the P90


def held_back(lay) -> str | None:
    """None when the layout's P75, P90 and energy uncertainty may be given; otherwise why not: "complex" (one turbine
    or more flagged as complex terrain) or "old" (a result from before the flag was kept). A site without a mast has no
    exceedance levels to hold back: None."""
    if not isinstance(lay, dict):
        return None
    u = lay.get("uncertainty")
    if not isinstance(u, dict):
        return None
    if u.get("withheld"):
        return u["withheld"]
    pos = lay.get("positions") or []
    if not pos or any("complex_terrain" not in q for q in pos):
        return OLD
    return COMPLEX if any(q.get("complex_terrain") for q in pos) else None


def instead(reason: str | None) -> str:
    """The words printed where the P75 and the P90 would stand."""
    return INSTEAD if reason == COMPLEX else INSTEAD_OLD if reason == OLD else ""


def why(lay: dict, reason: str | None) -> str:
    if reason == COMPLEX:
        pos = lay.get("positions") or []
        n = sum(1 for q in pos if q.get("complex_terrain"))
        return (f"{n} of the {len(pos)} turbine{'s' if len(pos) != 1 else ''} {'stand' if n != 1 else 'stands'} in complex terrain. "
                "There the program's way of carrying the wind's uncertainty into the energy is not reliable, so it gives no "
                "P75, no P90 and no uncertainty on the energy: they need an independent flow study. The P50 stays, with its "
                "caution, and so does the wind speed uncertainty at each turbine.")
    if reason == OLD:
        return ("This result is older than the program's check for complex terrain, so its P75, P90 and energy uncertainty "
                "are not shown. Run Layout and energy again to see whether they can be given.")
    return ""


def hold_back(lay):
    """In place: take the P75, the P90 and the energy uncertainty out of a layout result where held_back says so, and
    put what to say instead. Returns the same object (or what was given, when it is not a layout result)."""
    reason = held_back(lay)
    if not reason:
        return lay
    u = lay["uncertainty"]
    if not u.get("withheld"):
        lay["uncertainty"] = {**{k: u[k] for k in KEEP if k in u}, "withheld": reason, "instead": instead(reason),
                              "why": why(lay, reason)}
    lay.pop("energy_per_speed", None)                       # "one per cent more wind gives": the P90 follows from it
    for q in lay.get("positions") or []:
        q.pop("sigma_energy_pct", None)
    return lay


def kept_layout(kept: dict, run_layout: dict | None) -> tuple:
    """A kept layout's 10-year P90 and the words in its place: (value, None) when it may be given, else (None, words).
    run_layout: the layout result set aside with it, when there is one; it decides. Without it, a record written
    under this rule says itself; an older one that holds a P90 cannot say whether it may stand, so it is not shown."""
    if run_layout is not None:
        if run_layout.get("uncertainty") is None:
            return None, "no P90: wind not measured"
        reason = held_back(run_layout)
    elif "exceedance_withheld" in kept:
        reason = kept["exceedance_withheld"]
    else:
        reason = OLD if kept.get("p90_10_year_gwh") is not None else None
    if reason:
        return None, f"no P90: {instead(reason)}"
    v = kept.get("p90_10_year_gwh")
    return (v, None) if v is not None else (None, "no P90: wind not measured")
