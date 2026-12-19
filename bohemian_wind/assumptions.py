"""The screening assumptions the program starts from, each said for what it is.

A default is a number somebody chose. Four kinds are kept apart, so that a screening choice is never read as an
engineering conclusion:

    engineering assumption   a working value for a first look; no regulation and no measurement stands behind it
    regulatory requirement   a rule that applies to the site, entered by the user with where it is written
    user-defined             a value the user set for this run or keeps in a screening profile
    measurement-validated    a value derived from recorded measurements, with where the derivation can be read

Every default the program ships is an engineering assumption and is marked provisional: it is to be replaced by a value
derived from public measurement data as the benchmarks are run. The program ships no regulatory value for any country:
setbacks and limits differ by country and by project, and none has been verified here.

A screening profile is a named set of values for a country, a project stage or a turbine class, kept on the user's own
computer (~/.bohemian-wind/screening_profiles.json). The built-in profile is the general one below.

[COMPLIANCE] These are screening settings for a developer's first look. They are not a constraint study and not a
statement of what any authority requires.
"""
from __future__ import annotations

import json
import math
import re
from datetime import datetime
from pathlib import Path

ENGINEERING, REGULATORY, USER, VALIDATED = ("engineering assumption", "regulatory requirement", "user-defined",
                                            "measurement-validated")
KINDS = (ENGINEERING, REGULATORY, USER, VALIDATED)
GENERAL = "general"
FORMAT = "bohemian-wind-screening-profiles/1"


class AssumptionError(ValueError):
    pass


def slope_degrees(pct: float) -> float:
    """A slope in percent (rise over run, times 100) as an angle in degrees. 15 % is 8.5 degrees; 100 % is 45."""
    return math.degrees(math.atan(float(pct) / 100.0))


# key: (label, value, unit, tool, basis, how it is to be replaced)
SHIPPED = {
    "density_mw_km2": ("Capacity for each km² of land left", 5.0, "MW/km²", "site_check",
                       "A common rule of thumb for a first look (for example NREL technical report TP-7A40-52360, 2011, appendix A, which "
                       "also gives 1 to 11 MW/km² for built plants). Real density follows from rotor diameter, spacing, the shape of the "
                       "land and the prevailing wind.",
                       "Give a rotor diameter and a rated power and the capacity is counted from turbine spacing instead."),
    "home_setback_m": ("Distance kept from homes and other sensitive buildings", 500.0, "m", "site_check",
                       "A screening distance. The distance a project needs follows from noise, shadow flicker, turbine size and the "
                       "rules that apply to the site.",
                       "Set from the project's own noise and flicker runs, or from the applicable rule entered in a profile."),
    "other_building_setback_m": ("Distance kept from buildings that are not homes", None, "m", "site_check",
                                 "Until a value is set, buildings mapped as sheds, barns, warehouses and the like are kept at the same "
                                 "distance as homes.",
                                 "Set by the user for the project; tip height is a common starting point."),
    "road_setback_m": ("Distance kept from main roads", 250.0, "m", "site_check",
                       "A screening distance, of the order of a tip height and a margin.",
                       "Set from turbine dimensions and the road authority's rule for the site."),
    "line_setback_m": ("Distance kept from power lines", 250.0, "m", "site_check",
                       "A screening distance, set apart from the road distance.",
                       "Set from the line's voltage and corridor width, turbine dimensions and the grid operator's rule."),
    "protected_buffer_m": ("Distance kept from protected areas", 0.0, "m", "site_check",
                           "Protected areas are ruled out whole; no further distance is added.", "Set from the applicable rule."),
    "slope_max_pct": ("Slope above which ground is marked challenging", 15.0, "%", "site_check",
                      "A screening threshold for crane pads and access roads: 15 % is 8.5 degrees. Steeper ground is marked, and is ruled "
                      "out only when the user asks.",
                      "Set from the transport and crane requirements of the turbine chosen."),
    "spacing_downwind_d": ("Spacing along the prevailing wind", 7.0, "rotor diameters", "site_check",
                           "A common first-look spacing; used only when a rotor diameter is given.",
                           "Replaced by a layout run, which places turbines by energy and wakes."),
    "spacing_crosswind_d": ("Spacing across the prevailing wind", 4.0, "rotor diameters", "site_check",
                            "A common first-look spacing; used only when a rotor diameter and a prevailing direction are given.",
                            "Replaced by a layout run."),
    "atlas_speed_allowance_pct": ("Low and high case for a wind nobody measured", 15.0, "% of wind speed", "wind_climate",
                                  "A sensitivity case, not a statistical uncertainty and not a P90: the low and high wind are the atlas "
                                  "value less and plus this share.",
                                  "Replaced as atlas values are compared with public masts in the open benchmark programme."),
    "map_close_pct": ("Two wind maps within this are in close agreement", 2.0, "%", "flow_compare",
                      "A screening band. Two models that agree may both be wrong: agreement is not accuracy against measurements.",
                      "Replaced when maps are tested against withheld masts."),
    "map_investigate_pct": ("Two wind maps further apart than this need investigating", 5.0, "%", "flow_compare",
                            "A screening band; between the two bands a place is worth a review.",
                            "Replaced when maps are tested against withheld masts."),
}


def home() -> Path:
    return Path.home() / ".bohemian-wind" / "screening_profiles.json"


def _load(path: Path | None = None) -> dict:
    p = Path(path) if path else home()
    if not p.exists():
        return {}
    try:
        obj = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise AssumptionError(f"The screening profiles file could not be read ({p}): {e}") from e
    return dict(obj.get("profiles") or {})


def slug(name: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", str(name).strip().lower()).strip("-")
    if not s:
        raise AssumptionError("A profile needs a name.")
    if s == GENERAL:
        raise AssumptionError("'general' is the built-in profile; give yours another name.")
    return s


def profiles(path: Path | None = None) -> list:
    """The built-in general profile, then the user's own."""
    out = [{"key": GENERAL, "name": "General screening (provisional)", "country": "", "stage": "first look", "technology": "",
            "values": {k: v[1] for k, v in SHIPPED.items() if v[3] == "site_check" and v[1] is not None},
            "kinds": {}, "sources": {}, "note": "The program's own starting values. None is a regulatory requirement of any country.",
            "built_in": True}]
    for key, p in sorted(_load(path).items()):
        out.append({"key": key, "built_in": False, **p})
    return out


def profile(key: str | None, path: Path | None = None) -> dict:
    key = (key or GENERAL).strip().lower()
    for p in profiles(path):
        if p["key"] == key or p["name"].lower() == key:
            return p
    raise AssumptionError(f"No screening profile is called {key!r}. Known: {', '.join(p['key'] for p in profiles(path))}.")


def save_profile(name: str, values: dict, country: str = "", stage: str = "", technology: str = "", kinds: dict | None = None,
                 sources: dict | None = None, note: str = "", path: Path | None = None) -> dict:
    """Keep a named set of screening values. A value called a regulatory requirement or measurement-validated must say
    where that is written: a regulation by name and clause, or where the derivation can be read."""
    key = slug(name)
    kinds, sources = dict(kinds or {}), dict(sources or {})
    clean = {}
    for k, v in (values or {}).items():
        if k not in SHIPPED:
            raise AssumptionError(f"{k!r} is not a screening setting. Settings: {', '.join(SHIPPED)}.")
        if v is None or v == "":
            continue
        try:
            clean[k] = float(v)
        except (TypeError, ValueError) as e:
            raise AssumptionError(f"{SHIPPED[k][0]}: {v!r} is not a number.") from e
        if clean[k] < 0:
            raise AssumptionError(f"{SHIPPED[k][0]} cannot be negative.")
        kind = kinds.get(k) or USER
        if kind not in KINDS:
            raise AssumptionError(f"{kind!r} is not a kind of value. Kinds: {', '.join(KINDS)}.")
        if kind in (REGULATORY, VALIDATED) and not str(sources.get(k) or "").strip():
            raise AssumptionError(f"{SHIPPED[k][0]} is called a {kind}: say where that is written (source).")
        kinds[k] = kind
    if not clean:
        raise AssumptionError("A profile needs at least one value.")
    p = Path(path) if path else home()
    all_ = _load(p)
    all_[key] = {"name": str(name).strip(), "country": str(country or "").strip(), "stage": str(stage or "").strip(),
                 "technology": str(technology or "").strip(), "values": clean, "kinds": {k: kinds[k] for k in clean},
                 "sources": {k: str(sources[k]).strip() for k in clean if sources.get(k)}, "note": str(note or "").strip(),
                 "saved": datetime.now().strftime("%Y-%m-%d %H:%M")}
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps({"format": FORMAT, "profiles": all_}, indent=1), encoding="utf-8")
    return {"key": key, "built_in": False, **all_[key]}


def resolve(given: dict, profile_key: str | None = None, tool: str = "site_check", path: Path | None = None) -> tuple:
    """(settings, rows): the value each setting takes, and a line for the record saying what kind of value it is.
    given: what the user set for this run (None where nothing was set). Order: this run, then the profile, then shipped."""
    prof = profile(profile_key, path)
    settings, rows = {}, []
    for key, (label, shipped, unit, owner, basis, replace) in SHIPPED.items():
        if owner != tool:
            continue
        if key in prof["values"] and not prof["built_in"]:
            base, kind = float(prof["values"][key]), prof["kinds"].get(key) or USER
            source = prof["sources"].get(key) or f"profile '{prof['name']}'"
        else:
            base, kind, source = shipped, ENGINEERING, "the program's starting value (provisional)"
        run_value = given.get(key)
        if run_value is not None and (base is None or float(run_value) != float(base)):
            value, kind, source = float(run_value), USER, "set for this run"
        else:
            value = base
        settings[key] = value
        rows.append({"key": key, "label": label, "value": value, "unit": unit, "kind": kind, "source": source,
                     "shipped": shipped, "provisional": kind == ENGINEERING, "basis": basis, "to_replace": replace})
    return settings, rows, {"key": prof["key"], "name": prof["name"], "country": prof.get("country", ""),
                            "stage": prof.get("stage", ""), "technology": prof.get("technology", "")}


def shown(value, unit: str) -> str:
    if value is None:
        return "not set"
    if unit == "%":
        return f"{value:g} % ({slope_degrees(value):.1f}°)" if value else "0 %"
    return f"{value:g} {unit}"


def table(rows: list) -> dict:
    """The assumptions as a table for a result screen or a report."""
    return {"title": "Assumptions used", "head": ["Setting", "Value", "Kind", "From", "Program's starting value"],
            "rows": [[r["label"], shown(r["value"], r["unit"]), r["kind"] + (" (provisional)" if r["provisional"] else ""), r["source"],
                      shown(r["shipped"], r["unit"])] for r in rows],
            "note": "An engineering assumption is a working value for a first look: no regulation and no measurement stands behind it. "
                    "Set the values that apply to the site, or keep them in a screening profile."}
