"""The profile check (v0.3.11): a cup that disagrees grossly with the cups at other heights is flagged for the weeks it
does, and only that cup.

Fixed before the first run, from a public mast seen in the open benchmark (BW-04): one of two top cups read ten times its
twin for months, and the program, preferring the cup that reads higher as the one outside the mast's wake, took it as
the top-height wind. Here, on invented data with a known shear of 0.2: the cup reading ten times is flagged on the days
it does and on no day after; its twin and the cups below are flagged on no day; the combined top-height series keeps the
true mean within 1 % over the records it holds; a cup reading 3 % low (a calibration drift, which the drift check reports) is not flagged."""
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from bohemian_wind import qc  # noqa: E402
from bohemian_wind.analysis import height_series  # noqa: E402
from bohemian_wind.points import Sensor  # noqa: E402
from bohemian_wind.sympro import Dataset  # noqa: E402


def _mast(scale_from=None, scale_to=None, factor=10.0, drift=None):
    rng = np.random.default_rng(7)
    idx = pd.date_range("2025-01-01", periods=144 * 120, freq="10min")
    u80 = np.clip(rng.weibull(2.0, len(idx)) * 7.5, 0.3, None)
    wd = rng.uniform(0, 360, len(idx))
    data = {}
    sensors = []
    for ch, h, name in ((1, 80.0, "a"), (2, 80.0, "b"), (3, 60.0, ""), (4, 40.0, ""), (5, 20.0, "")):
        x = u80 * (h / 80.0) ** 0.2 * (1 + rng.normal(0, 0.03, len(idx)))
        col = f"WS{ch}_Avg"
        data[col] = x
        sensors.append(Sensor(channel=ch, kind="wind_speed", ch_type="Anem", height=h, bearing=name.upper(), units="m/s",
                              cols={"Avg": col}))
    data["WD1_Avg"] = wd
    sensors.append(Sensor(channel=9, kind="wind_direction", ch_type="Vane", height=78.0, bearing="", units="deg", cols={"Avg": "WD1_Avg"}))
    df = pd.DataFrame(data, index=idx)
    if scale_from:
        df.loc[scale_from:scale_to, "WS2_Avg"] *= factor
    if drift:
        df.loc[drift:, "WS4_Avg"] *= 0.97
    ds = Dataset(files=[], data=df, columns={}, site={}, loggers=[], ipacks=[], channel_history=pd.DataFrame())
    return ds, sensors, u80, idx


def test_a_cup_reading_ten_times_its_twin_is_flagged_for_those_weeks_only():
    ds, sensors, u80, idx = _mast("2025-01-10", "2025-03-10 23:50")
    r = qc.run_qc(ds, sensors)
    fl = {s.label: r["flags"][s.label]["profile"] for s in sensors if s.kind == "wind_speed"}
    bad = [s for s in sensors if s.channel == 2][0].label
    days = fl[bad].groupby(idx.floor("D")).mean()
    faulty = (days.index >= "2025-01-10") & (days.index <= "2025-03-10")
    assert (days[faulty] > 0.99).mean() > 0.95                      # flagged on the faulty days (the edges may lag)
    assert not fl[bad][idx >= pd.Timestamp("2025-03-16")].any()     # and on no day once the fault has gone
    for s in sensors:
        if s.kind == "wind_speed" and s.label != bad:
            assert not fl[s.label].any(), s.label                    # its twin and the cups below: never
    hs, pairs = height_series(ds, r, [s for s in sensors])
    top = hs[80.0]["ws"]
    truth = pd.Series(u80, index=idx)[top.notna()]                   # (the spike check thins this random wind: same records)
    assert abs(top.mean() / truth.mean() - 1) < 0.01                 # the top height keeps its true mean
    assert "profile" in qc.FLAG_ORDER and qc.flag_summary(r)["profile"].sum() == int(fl[bad].sum())


def test_a_small_drift_and_a_clean_mast_raise_no_profile_flag():
    ds, sensors, _, _ = _mast(drift="2025-02-01")
    r = qc.run_qc(ds, sensors)
    assert not any(r["flags"][s.label]["profile"].any() for s in sensors if s.kind == "wind_speed")
