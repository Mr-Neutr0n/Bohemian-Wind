"""Evidence states, the site check from a boundary, and a project's decision record.
Run: python -m pytest tests/test_sitecheck.py -q"""
import json
import sys
from datetime import date
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from bohemian_wind import decide, demo, sitecheck, terrain, toolbox  # noqa: E402
from bohemian_wind import evidence as ev  # noqa: E402
from bohemian_wind.toolbox import sitecheck as tool  # noqa: E402

LAT, LON, D = -5.0, 35.0, 1 / 111.0
SQUARE = [[(LAT - 2 * D, LON - 2 * D), (LAT - 2 * D, LON + 2 * D), (LAT + 2 * D, LON + 2 * D), (LAT + 2 * D, LON - 2 * D)]]


def grid(res=40.0):
    return terrain.from_function(lambda x, y: np.zeros_like(x, dtype=float), LAT, LON, half_km=4.2, res=res, source="flat")


def state(res, key):
    return next(x for x in res["evidence"] if x["key"] == key)


def test_states_keep_none_mapped_apart_from_confirmed_absent():
    none = ev.mapped("Homes", 0, "a map")
    assert none["state"] == ev.NONE_MAPPED and none["confidence"] == ev.LOW
    absent = ev.with_person(none, {"state": "absent", "by": "A. Surveyor", "date": "2026-12-01", "note": "walked the site"})
    assert absent["state"] == ev.ABSENT and absent["confidence"] == ev.HIGH and "A. Surveyor" in absent["source"]
    assert ev.with_person(none, {"state": "absent"})["confidence"] == ev.MODERATE            # who and when not recorded
    clash = ev.with_person(ev.mapped("Homes", 12, "a map"), {"state": "absent", "by": "A", "date": "2026"})
    assert clash["state"] == ev.CONFLICTING and "12" in clash["note"]
    assert ev.with_person(none, {"state": "present", "by": "A", "date": "2026"})["state"] == ev.PRESENT
    assert ev.mapped("Homes", None, "", asked=False)["state"] == ev.UNKNOWN
    with pytest.raises(ev.EvidenceError):
        ev.with_person(none, {"state": "maybe"})
    with pytest.raises(ev.EvidenceError):
        ev.line("Homes", "probably fine")
    assert [x["state"] for x in ev.weakest([none, clash, ev.mapped("Roads", None, "", asked=False)])] == [ev.CONFLICTING, ev.UNKNOWN, ev.NONE_MAPPED]


def test_well_mapped_site_land_counted_once_and_capacity_states_its_assumptions():
    g = grid()
    layers = sitecheck.parse(tool.example_answer(LAT, LON))
    assert {k: len(v) for k, v in layers.items()} == {"homes": 20, "roads": 1, "power_lines": 1, "substations": 1, "protected": 1}
    r = sitecheck.check(SQUARE, g, layers, asked=True, terrain_known=False)
    assert r["site_km2"] == pytest.approx(16.0, rel=0.02)
    alone, added = sum(s["alone_km2"] for s in r["steps"]), sum(s["added_km2"] for s in r["steps"])
    assert alone > added + 0.5                                        # the road, the line and the reserve cross
    assert added == pytest.approx(r["excluded_km2"], abs=0.01)        # land under two rules is counted once
    assert r["left_km2"] == pytest.approx(r["site_km2"] - r["excluded_km2"], abs=0.002)
    assert float(r["_ruled"].sum()) * g.res ** 2 / 1e6 == pytest.approx(r["excluded_km2"], abs=0.002)
    # the road alone: 4 km of it inside, 250 m each side
    road = next(s for s in r["steps"] if s["key"] == "roads")
    assert road["alone_km2"] == pytest.approx(4.0 * 0.5, rel=0.06)
    cap = r["capacity"]
    assert cap["mw"] == pytest.approx(r["left_km2"] * 5.0, abs=0.51) and any("assumption" in a for a in cap["assumptions"])
    assert any("not yet known" in a and "slope" in a and "wind" in a for a in cap["assumptions"])
    assert state(r, "homes")["state"] == ev.PRESENT and state(r, "homes")["confidence"] == ev.MODERATE and not r["sparse"]
    assert state(r, "slope")["state"] == ev.UNKNOWN and state(r, "wind")["state"] == ev.UNKNOWN
    assert r["nearest_substation_km"] == pytest.approx(np.hypot(3.6, 1.5), abs=0.15) and r["homes_inside"] == 20
    twice = sitecheck.check(SQUARE, g, layers, asked=True, settings={"density_mw_km2": 10.0}, terrain_known=False)
    assert twice["capacity"]["mw"] == pytest.approx(2 * cap["mw"], abs=1.0)


def test_sparse_map_not_asked_and_conflicting_cases():
    g = grid(60.0)
    empty = sitecheck.parse({"elements": []})
    r = sitecheck.check(SQUARE, g, empty, asked=True, terrain_known=True)
    assert r["sparse"] and state(r, "homes")["state"] == ev.NONE_MAPPED and "not mapped, not empty" in state(r, "homes")["note"]
    assert r["excluded_km2"] == 0 and state(r, "slope")["state"] == ev.PRESENT
    r = sitecheck.check(SQUARE, g, None, asked=False)
    assert all(state(r, k)["state"] == ev.UNKNOWN for k, _ in sitecheck.LAYERS) and r["counts"]["homes"] == 0
    layers = sitecheck.parse(tool.example_answer(LAT, LON))
    r = sitecheck.check(SQUARE, g, layers, asked=True, confirmed={"protected": {"state": "absent", "by": "A", "date": "2026-12-01"},
                                                                  "power_lines": {"state": "present"}})
    assert state(r, "protected")["state"] == ev.CONFLICTING and r["evidence_counts"][ev.CONFLICTING] == 1
    assert state(r, "power_lines")["state"] == ev.PRESENT
    r = sitecheck.check(SQUARE, g, empty, asked=True, confirmed={"protected": {"state": "absent", "by": "A", "date": "2026-12-01"}})
    assert state(r, "protected")["state"] == ev.ABSENT and state(r, "homes")["state"] == ev.NONE_MAPPED
    with pytest.raises(sitecheck.SiteCheckError, match="topics are"):
        sitecheck.check(SQUARE, g, empty, asked=True, confirmed={"dragons": {"state": "absent"}})


def test_the_tool_writes_the_record_the_gis_file_and_a_boundary_a_project_takes(tmp_path):
    rec = toolbox.run("site_check", {}, out=tmp_path / "run", example=True)
    r, out = rec["result"], tmp_path / "run"
    assert "assumption" in r["headline"] and (out / "site_check_map.png").stat().st_size > 5000
    html = (out / "decision_record.html").read_text(encoding="utf-8")
    assert "none mapped" in html.lower() and "no overall score" in html.lower() and "accredited" in html
    gj = json.loads((out / "site_check.geojson").read_text(encoding="utf-8"))
    assert {f["properties"]["layer"] for f in gj["features"]} == {"boundary", "homes", "roads", "power_lines", "substations", "protected"}
    assert rec["input_files"] and rec["notice"]
    from bohemian_wind.environment import constraints
    b = constraints.read_features(out / "boundary.geojson")           # the boundary goes on into a project as it is
    assert len(b) == 1 and b[0].kind == "polygon" and len(b[0].coords[0]) >= 4
    with pytest.raises(toolbox.ToolError, match="topic: absent"):
        toolbox.run("site_check", {**rec["inputs"], "confirmed": "protected"}, out=tmp_path / "bad")
    r2 = toolbox.run("site_check", {**rec["inputs"], "confirmed": "protected: absent", "confirmed_by": "A", "confirmed_date": "2026-12-01"},
                     out=tmp_path / "clash")["result"]
    assert any("disagree" in c for c in r2["cautions"])


def test_the_demo_shows_none_mapped_apart_from_confirmed_absent(tmp_path):
    p = demo.create(tmp_path / "Demo Ridge", today=date(2026, 11, 18))
    p.run("data", log=lambda m: None)
    lines = {x["key"]: x for x in decide.lines(p)}
    assert lines["aviation"]["state"] == ev.ABSENT and "Demo user" in lines["aviation"]["source"]
    assert lines["telecom"]["state"] == ev.NONE_MAPPED and lines["grid"]["state"] == ev.UNKNOWN
    assert lines["protected"]["state"] == ev.PRESENT and lines["protected"]["count"] == 2 and lines["heritage"]["count"] == 1
    assert lines["homes"]["state"] == ev.PRESENT and lines["homes"]["count"] == 40 and lines["wind"]["state"] == ev.PRESENT
    rec = decide.record(p)
    html = (p.folder / rec["file"]).read_text(encoding="utf-8")
    assert "confirmed absent" in html and "none mapped" in html and "Mean wind speed" in html
    p.update("evidence", {"homes": {"state": "absent", "by": "B", "date": "2026-12-02"}, "aviation": ""})
    lines = {x["key"]: x for x in decide.lines(p)}
    assert lines["homes"]["state"] == ev.CONFLICTING and lines["aviation"]["state"] == ev.NONE_MAPPED
    from bohemian_wind.project import ProjectError
    with pytest.raises(ProjectError, match="no evidence topic"):
        p.update("evidence", {"dragons": "absent"})
    out = toolbox.run("decision_record", {"project": str(p.folder), "confirmed": "grid: present", "confirmed_by": "C"}, out=tmp_path / "rec")
    assert out["result"]["data"]["counts"][ev.CONFLICTING] == 1 and (tmp_path / "rec" / "decision_record.html").is_file()


def test_a_reported_figure_traces_to_its_input_and_run(tmp_path):
    pytest.importorskip("py_wake")
    from bohemian_wind import provenance, review
    p = demo.create(tmp_path / "Demo Ridge", today=date(2026, 11, 18))
    assert [s["state"] for s in review.stages(p)][1:3] == ["not started", "not started"]
    for step in ("data", "longterm", "map", "layout"):
        p.run(step, log=lambda m: None)
    rep = review.report(p)
    net = next(f for f in rep["figures"] if f["label"] == "Net energy, P50")
    lay, prov = p.result("layout"), provenance.record(p)["steps"]["layout"]
    assert net["value"] == lay["p50_gwh"] and net["step"] == "layout" and net["ran_at"] == lay["at"] and not net["stale"]
    assert net["inputs_mark"] == review._mark(prov["inputs_mark"]) and len(net["inputs_mark"]) == 12
    assert any("boundary.geojson" in f and prov["input_files"]["boundary_file"]["mark"] in f for f in net["input_files"])
    html = (p.folder / rep["file"]).read_text(encoding="utf-8")
    assert net["inputs_mark"] in html and f"{lay['p50_gwh']:.1f} GWh a year" in html and "accredited" in html and "no overall score" in html.lower()
    states = {s["key"]: s["state"] for s in rep["stages"]}
    assert states["measure"] in ("complete", "complete with open points") and states["design"] == "complete with open points"       # step 5 not run
    # change an input: the figure is shown as out of date, with the reason, and its mark no longer matches the settings
    p.update("layout", {"n_turbines": 8})
    rep2 = review.report(p)
    net2 = next(f for f in rep2["figures"] if f["label"] == "Net energy, P50")
    assert net2["stale"] and "<s>" in (p.folder / rep2["file"]).read_text(encoding="utf-8")
    out = toolbox.run("project_report", {"project": str(p.folder)}, out=tmp_path / "rep")
    assert (tmp_path / "rep" / "consolidated_report.html").is_file() and any(r[5] for r in out["result"]["tables"][0]["rows"])
