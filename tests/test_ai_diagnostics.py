"""The first learned check: tested on invented masts it has not seen, against a simple and a physical baseline, with
the cases where it does worse recorded as such. Run: python -m pytest tests/test_ai_diagnostics.py -q"""
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from bohemian_wind import models, toolbox  # noqa: E402
from bohemian_wind.ai import diagnostics as dg  # noqa: E402


def test_the_experiment_counts_found_missed_and_false_for_every_method_and_hides_no_loss():
    ex = dg.experiment(seeds=range(201, 207))                      # seeds other than the tool's own scoreboard
    n = ex["masts"]
    assert n == 6 and set(ex["verdict"]) == set(dg.FAULTS) and set(ex["verdict"].values()) <= {"improved", "no change", "worse"}
    assert all(ex["found"]["learned"][k] == n for k in ("dead for 20 hours", "iced: 40 % low for 12 hours"))
    assert ex["found"]["simple rules"]["dragging: 12 % low for 5 days"] == 0 < ex["found"]["learned"]["dragging: 12 % low for 5 days"]
    assert all(v < 0.5 for v in ex["false_alert_clean_pct"].values())          # a mast with no fault stays almost unflagged
    for k in dg.FAULTS:                                                          # the verdict is what the counts say
        best = max(ex["found"]["simple rules"][k], ex["found"]["physical"][k])
        want = "improved" if ex["found"]["learned"][k] > best else "worse" if ex["found"]["learned"][k] < best else "no change"
        assert ex["verdict"][k] == want
    assert "No real measurements" in ex["note"]
    m = models.get("ai", "cup_consistency")
    assert m.label == "Experimental" and not m.default and "No test on real measurements" in m.evidence


def test_a_suggestion_never_changes_the_data_and_the_tool_shows_all_three_side_by_side(tmp_path):
    clean = dg.invented_mast(3, days=40)
    before = clean.copy()
    flags = dg.learned(clean)
    assert clean.equals(before) and flags.shape == clean.shape and float(flags.to_numpy().mean()) < 0.005
    two = clean[["ws_100m", "ws_60m"]].copy()
    two.iloc[2000:2200, 1] = 0.0                                                 # with two cups both are suggested: which is wrong cannot be told
    f2 = dg.learned(two)
    assert f2.iloc[2000:2200].to_numpy().mean() > 0.8 and np.array_equal(f2["ws_100m"].to_numpy(), f2["ws_60m"].to_numpy())
    rec = toolbox.run("instrument_diagnostics", {}, out=tmp_path / "d", example=True)
    r = rec["result"]
    assert r["data"]["suggestions"] > 0 and "Nothing was removed" in r["headline"] and len(r["tiles"]) == 3
    board = r["tables"][1]
    assert any(row[4] in ("improved", "no change", "worse") for row in board["rows"]) and "shown, not hidden" in board["note"]
    assert rec["models"]["ai:cup_consistency"] == "1" and (tmp_path / "d" / "suggestions.csv").is_file()
