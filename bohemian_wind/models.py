"""The model catalogue: every calculation method the program can run, with what it needs, what it assumes, its
licence, its version and how far it has been tested.

A model plugs in through an adapter: a function that takes the shared inputs of its family and returns results in
common units. The families and their adapters:

flow     adapter(ctx) -> FlowResult      wind speed at every cell over the speed at the reference point, per sector
wake     adapter(inflow, turbine, x, y)  -> (gross, net) MWh a year per turbine
noise, flicker, longterm                 listed here; their adapters live with their steps

Evidence labels say how far a model has been tested. They never restrict who may use it:
Experimental   known source and rights, documented inputs and limits, a reproducible example
Benchmarked    published results on reproducible cases with a reference (docs/validation.md)
Recommended    acceptance criteria set beforehand and independent evidence for a defined use

A model that is added never replaces a default: the defaults are named here and change only by a decision.
[COMPLIANCE] Every model gives developer-prepared screening estimates, whatever its label.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Callable

LABELS = ("Experimental", "Benchmarked", "Recommended")
FAMILIES = {"flow": "Wind flow over terrain", "wake": "Wakes and farm energy", "noise": "Noise at homes",
            "flicker": "Shadow flicker", "longterm": "Long-term correction", "resource": "Wind resource without a mast",
            "ai": "Learned adjustments (optional)"}


@dataclass
class Model:
    key: str
    family: str
    name: str
    method: str
    inputs: str
    assumptions: str
    computing: str
    licence: str
    source: str
    label: str = "Experimental"
    evidence: str = ""                 # what the label rests on
    default: bool = False              # the family's guided default
    bundled: bool = True               # comes with the program; False: an optional install of the user's
    version: Callable[[], str] | None = field(default=None, repr=False)
    available: Callable[[], tuple] | None = field(default=None, repr=False)   # -> (bool, why not)
    adapter: Callable | None = field(default=None, repr=False)

    def describe(self) -> dict:
        d = {k: v for k, v in asdict(self).items() if k not in ("version", "available", "adapter")}
        try:
            d["version"] = self.version() if self.version else ""
        except Exception:  # noqa: BLE001
            d["version"] = ""
        try:
            ok, why = self.available() if self.available else (True, "")
        except Exception as e:  # noqa: BLE001
            ok, why = False, str(e)
        d["available"], d["not_available_because"] = bool(ok), why
        d["family_name"] = FAMILIES.get(self.family, self.family)
        return d


_REGISTRY: dict = {}


class ModelError(RuntimeError):
    pass


def register(model: Model) -> Model:
    if model.label not in LABELS:
        raise ModelError(f"Unknown evidence label {model.label!r} for {model.key}.")
    if model.family not in FAMILIES:
        raise ModelError(f"Unknown model family {model.family!r} for {model.key}.")
    key = (model.family, model.key)
    if model.default and any(m.default for k, m in _REGISTRY.items() if k[0] == model.family and k != key):
        raise ModelError(f"The family {model.family} has its default already: a model that is added never replaces it.")
    _REGISTRY[key] = model
    return model


def _load() -> None:
    """Bring in the modules that register models (cheap: they import their heavy packages only when run)."""
    from .flow import fields  # noqa: F401, PLC0415
    from .energy import wakes  # noqa: F401, PLC0415
    for name in ("flow.windninja", "energy.floris_engine", "energy.foxes_engine", "environment.noise", "environment.flicker",
                 "longterm", "resource", "ai.catalogue"):
        try:
            __import__(f"{__package__}.{name}")
        except ImportError:
            pass


def get(family: str, key: str) -> Model:
    _load()
    try:
        return _REGISTRY[(family, key)]
    except KeyError:
        raise ModelError(f"Unknown {family} model {key!r}. Choose one of: {', '.join(keys(family))}.") from None


def keys(family: str) -> list:
    _load()
    return [k for f, k in _REGISTRY if f == family]


def default(family: str) -> str:
    _load()
    return next(k for (f, k), m in _REGISTRY.items() if f == family and m.default)


def catalogue(family: str | None = None) -> list:
    _load()
    order = list(FAMILIES)
    rows = [m.describe() for (f, _), m in _REGISTRY.items() if family in (None, f)]
    return sorted(rows, key=lambda r: (order.index(r["family"]), not r["default"], r["name"].lower()))


def versions() -> dict:
    """Versions of every available model, for the record kept with a result."""
    return {f"{r['family']}:{r['key']}": r["version"] for r in catalogue() if r["available"] and r["version"]}


def text(rows: list | None = None) -> str:
    rows = catalogue() if rows is None else rows
    out, fam = [], None
    for r in rows:
        if r["family"] != fam:
            fam = r["family"]
            out.append(f"\n{r['family_name']}")
        mark = " (default)" if r["default"] else ""
        state = "" if r["available"] else f"  [not available: {r['not_available_because']}]"
        out.append(f"  {r['key']:<14} {r['name']}{mark}\n{'':17}{r['label']}; {r['licence']}"
                   + (f"; version {r['version']}" if r["version"] else "") + state)
    return "\n".join(out).lstrip("\n")


def main(argv=None) -> int:
    import argparse  # noqa: PLC0415
    import json  # noqa: PLC0415
    ap = argparse.ArgumentParser(prog="bohemian-wind models", description="The models the program can run, with licence, "
                                 "version and how far each has been tested.")
    ap.add_argument("family", nargs="?", choices=list(FAMILIES), help="one family only")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    rows = catalogue(a.family)
    print(json.dumps(rows, indent=1) if a.json else text(rows))
    return 0
