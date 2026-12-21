"""A third wake engine: FOXES (Fraunhofer IWES, MIT), beside PyWake and FLORIS.

An optional package (pip install foxes), listed as Experimental: it never takes the place of the default wake model.
Like FLORIS here, it gives a second opinion on the wake loss of a layout: the same inflow (the reference point's sector
wind at hub height at every turbine, no terrain speed-up), the same layout and the same generic power and thrust curve.
Two of its wake models are offered: Jensen's top-hat wake (k = 0.075, squares of the deficits added, as the FLORIS and
PyWake Jensen runs here) and the Gaussian wake of Bastankhah and Porte-Agel with its growth tied to the ambient
turbulence as Niayifar and Porte-Agel give it (k = 0.38 TI + 0.004; no wake-added turbulence).
"""
from __future__ import annotations

import warnings

import numpy as np

from .. import models as _models
from . import EnergyError
from .floris_engine import HOURS, WD, WS, curve, rose_table

FOXES_MODELS = {"foxes_jensen": ("Jensen_quadratic_k0075", "FOXES Jensen top-hat wake"),
                "foxes_gauss": ("Bastankhah2014_quadratic_ambk0_0.004_ambk1_0.38", "FOXES Gaussian wake (Bastankhah; growth from the ambient turbulence)")}


def _state() -> tuple:
    import importlib.util  # noqa: PLC0415
    return (True, "") if importlib.util.find_spec("foxes") else (False, "the FOXES package is not installed (pip install foxes)")


def _version() -> str:
    import importlib.metadata  # noqa: PLC0415
    return importlib.metadata.version("foxes")


def simulate(wt, hub_m: float, rotor_m: float, x, y, centres, f, A, k, ti: float, model: str = "foxes_gauss") -> tuple:
    """(gross, net after wakes): MWh a year per turbine, with the reference point's wind at every turbine."""
    if model not in FOXES_MODELS:
        raise EnergyError(f"Unknown FOXES wake model '{model}'. Choose one of: {', '.join(FOXES_MODELS)}.")
    try:
        import pandas as pd  # noqa: PLC0415
        import foxes  # noqa: PLC0415
        import foxes.variables as FV  # noqa: PLC0415
    except ImportError as e:
        raise EnergyError("This comparison needs the FOXES package (pip install foxes).") from e
    c = curve(wt)
    freq = rose_table(centres, f, A, k)
    WDg, WSg = np.meshgrid(WD, WS, indexing="ij")
    keep = freq.ravel() > 0
    weight = freq.ravel()[keep] / freq.sum()
    table = pd.DataFrame({"wd": WDg.ravel()[keep], "ws": WSg.ravel()[keep], "weight": weight})
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        mb = foxes.ModelBook()
        mb.turbine_types["bw_generic"] = foxes.models.turbine_types.PCtFile(
            data_source=pd.DataFrame({"ws": c["wind_speed"], "P": c["power"], "ct": c["thrust_coefficient"]}),
            col_ws="ws", col_P="P", col_ct="ct", D=float(rotor_m), H=float(hub_m), P_nominal=float(max(c["power"])),
            P_unit="kW", name="bw_generic")
        states = foxes.input.states.StatesTable(data_source=table, output_vars=[FV.WS, FV.WD, FV.TI, FV.RHO],
                                                var2col={FV.WS: "ws", FV.WD: "wd", FV.WEIGHT: "weight"},
                                                fixed_vars={FV.RHO: 1.225, FV.TI: float(ti)})     # the curve is at the site's density
        farm = foxes.WindFarm()
        for xi, yi in zip(np.asarray(x, float), np.asarray(y, float)):
            farm.add_turbine(foxes.Turbine(xy=np.array([xi, yi]), turbine_models=["bw_generic"]), verbosity=0)
        out = []
        with foxes.Engine.new("single", verbosity=0):
            for wakes_ in ([FOXES_MODELS[model][0]], []):
                algo = foxes.algorithms.Downwind(farm, states, wake_models=wakes_, rotor_model="centre", mbook=mb, verbosity=0)
                fr = algo.calc_farm()
                p = np.asarray(fr[FV.P].to_numpy(), dtype=float)
                w = np.asarray(fr[FV.WEIGHT].to_numpy(), dtype=float)
                w = w[:, None] if w.ndim == 1 else w
                out.append((p * w).sum(axis=0))
    scale = float(freq.sum()) * HOURS / 1000.0                  # kW on average over the hours within the speed range -> MWh a year
    net, gross = out
    return gross * scale, net * scale


for _key, (_wm, _name) in FOXES_MODELS.items():
    _models.register(_models.Model(
        _key, "wake", _name, f"FOXES wake model '{_wm}', run by Fraunhofer IWES's FOXES on the layout with one wind for the whole farm.",
        "The reference point's sector wind at hub height, turbulence intensity, the generic turbine's curve, the layout.",
        "The same wind at every turbine: terrain speed-ups are left out, so it is a second opinion on the wake loss, not a second "
        "energy estimate. No wake-added turbulence.", "Seconds for tens of turbines.", "FOXES: MIT (Fraunhofer IWES)",
        "github.com/FraunhoferIWES/foxes", label="Experimental",
        evidence="Run beside PyWake and FLORIS on the same row of turbines in the program's tests; no measurement test.",
        bundled=False, version=_version, available=_state))
