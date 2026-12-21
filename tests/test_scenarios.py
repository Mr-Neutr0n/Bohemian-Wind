"""The scenario manager (doc 47 section 2b, U6): duplicate, rename, compare and restore scenarios without copying
project folders by hand; each keeps its parent; the T07 walkthrough of doc 47 section 6c on the demo project.

Fixed before the first run:
  1. a scenario made from a kept one records that one as its parent and what was changed;
  2. removing one turbine changes the turbine count by exactly one and the capacity by exactly one rated power;
  3. the scenario table's changes are the differences of the kept figures (by hand);
  4. restoring the original brings back T07 and every original value exactly, and its files byte for byte, with no
     rerun; the other scenario stays kept; restoring that one brings it back the same way;
  5. renaming changes no file name and puts no step out of date; children keep pointing at it;
  6. a layout that was up to date and not kept is kept before a restore replaces it.
Run: python -m pytest tests/test_scenarios.py -q"""
import hashlib
import sys
from datetime import date
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

pytest.importorskip("py_wake")

from bohemian_wind import demo, layouts  # noqa: E402

quiet = lambda m: None  # noqa: E731


def digest(p, part):
    root = p.folder / part
    return {str(f.relative_to(p.folder)): hashlib.sha256(f.read_bytes()).hexdigest() for f in sorted(root.rglob("*")) if f.is_file()}


@pytest.fixture(scope="module")
def project(tmp_path_factory):
    p = demo.create(tmp_path_factory.mktemp("demo") / "Demo Ridge", today=date(2026, 11, 18))
    for step in ("data", "longterm", "map", "layout", "environment"):
        p.run(step, log=quiet)
    return p


def test_the_t07_walkthrough_keep_remove_run_compare_restore(project):
    p = project
    t0 = layouts.table(p)                                       # the demo keeps its designed layout as "Baseline"
    assert [r["name"] for r in t0["scenarios"]] == ["Baseline"] and t0["current"] == "Baseline"
    assert [d["name"] for d in t0["drafts"]] == ["Try a change"] and t0["drafts"][0]["parent"] == "Baseline"
    layouts.rename(p, "Baseline", "Original layout")
    orig = layouts.kept(p, "Original layout")
    assert orig["restorable"] and orig["parent"] is None and layouts.sets(p)[0]["parent"] in ("Original layout", None)
    before = {"layout": p.result("layout"), "environment": p.result("environment")}
    files_before = {**digest(p, "layout"), **digest(p, "environment")}
    ids = [q["id"] for q in before["layout"]["positions"]]
    assert "T07" in ids
    rated = before["layout"]["capacity_mw"] / len(ids)

    r = layouts.new_scenario(p, "Original layout", "Reduced impact", remove_ids=["T07"])
    assert r["parent"] == "Original layout" and r["changes"] == ["T07 removed"]
    assert p.status("layout") == "stale"                       # the draft puts the layout and all after it out of date
    assert layouts.kept(p, "Original layout")["figures"] == orig["figures"]      # the original stays as it was
    p.run("layout", log=quiet)
    p.run("environment", log=quiet)
    red = layouts.save(p, "Reduced impact")
    assert red["parent"] == "Original layout" and red["changes"] == ["T07 removed"]
    assert "T07" not in [q["id"] for q in red["positions"]]

    t = layouts.table(p)
    a, b = t["scenarios"]
    assert (a["name"], b["name"], t["current"]) == ("Original layout", "Reduced impact", "Reduced impact")
    assert b["turbines_change"] == -1 and b["capacity_mw_change"] == pytest.approx(-rated, abs=0.01)
    assert b["p50_gwh_change"] == pytest.approx(red["figures"]["p50_gwh"] - orig["figures"]["p50_gwh"], abs=0.01)   # by hand
    if a["noise_homes_over"] is not None:
        assert b["noise_homes_over_change"] == b["noise_homes_over"] - a["noise_homes_over"]
    assert b["noise_homes_over"] <= a["noise_homes_over"]      # one turbine fewer can only lower the noise at every home

    back = layouts.restore(p, "Original layout")
    assert back["kept_first"] is None and back["layout"] == "done" and back["environment"] == "done" and back["reports_put_back"]
    assert p.result("layout") == before["layout"] and p.result("environment") == before["environment"]
    assert "T07" in [q["id"] for q in p.result("layout")["positions"]]
    assert {**digest(p, "layout"), **digest(p, "environment")} == files_before
    assert [x["name"] for x in layouts.listing(p)] == ["Original layout", "Reduced impact"]     # the alternative stays
    assert layouts.current(p) == "Original layout"

    again = layouts.restore(p, "Reduced impact")
    assert again["layout"] == "done" and "T07" not in [q["id"] for q in p.result("layout")["positions"]]
    assert p.result("layout")["p50_gwh"] == red["figures"]["p50_gwh"]


def test_renaming_keeps_files_and_dates_and_children_follow(project):
    p = project
    status = {k: p.status(k) for k in ("layout", "environment")}
    files = sorted(f.name for f in (p.folder / "layouts").iterdir())
    layouts.rename(p, "Original layout", "Original")
    assert sorted(f.name for f in (p.folder / "layouts").iterdir()) == files
    assert {k: p.status(k) for k in ("layout", "environment")} == status
    assert layouts.kept(p, "Reduced impact")["parent"] == "Original"
    assert layouts.kept(p, "Original")["figures"]["n_placed"] == 10
    with pytest.raises(layouts.LayoutError):
        layouts.rename(p, "Original", "Reduced impact")         # taken
    layouts.restore(p, "Original")
    assert layouts.current(p) == "Original"


def test_a_layout_not_kept_is_kept_before_a_restore_replaces_it(project):
    p = project
    layouts.new_scenario(p, "Original", "Two moved", moves=[("T02", 0.0, 300.0), ("T05", 250.0, 0.0)])
    p.run("layout", log=quiet)
    unsaved_p50 = p.result("layout")["p50_gwh"]
    out = layouts.restore(p, "Original")
    assert out["kept_first"] and out["kept_first"].startswith("Before restoring Original")
    k = layouts.kept(p, out["kept_first"])
    assert k["figures"]["p50_gwh"] == unsaved_p50 and k["parent"] == "Original"
    assert k["changes"] == ["T02 moved +0 m east, +300 m north", "T05 moved +250 m east, +0 m north"]
    with pytest.raises(layouts.LayoutError):
        layouts.remove(p, "Original", "T01")                   # a kept scenario is never changed in place
