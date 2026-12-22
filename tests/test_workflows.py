"""Workflows by goal: one list, read by the screen, the command line and the assistant.

Reference cases: every item of every workflow opens a calculation, a screen or a tool that exists; the workflows have
the keys and names of the six home cards; a calculation an item needs is listed before it when it has not run; "Run
workflow" runs only what is missing or out of date, in order, and never a report; choosing a workflow puts nothing out
of date; a tool opened from a project starts with the project's files, which exist.
Run: python -m pytest tests/test_workflows.py -q"""
import re
import socket
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from bohemian_wind import demos, toolbox, workflows  # noqa: E402
from bohemian_wind.project import STEPS  # noqa: E402

JS = (Path(__file__).resolve().parents[1] / "bohemian_wind" / "app" / "static" / "app.js").read_text(encoding="utf-8")
quiet = lambda m: None  # noqa: E731


@pytest.fixture(scope="module")
def run_demo(tmp_path_factory):
    """Launakalana, every calculation run once with the internet blocked; shared by the tests below."""
    real = socket.socket.connect

    def connect(self, addr):
        if isinstance(addr, tuple) and addr[0] not in ("127.0.0.1", "::1", "localhost"):
            raise OSError("no internet in this test")
        return real(self, addr)
    socket.socket.connect = connect
    try:
        p = demos.create("png-launakalana", tmp_path_factory.mktemp("wf") / "Launakalana", log=quiet)
        for step in workflows.CALCS:
            p.run(step, log=quiet)
        yield p
    finally:
        socket.socket.connect = real


def test_every_item_of_every_workflow_opens_something_real():
    views = set(re.findall(r"view === '([a-z]+)'", JS))
    for w in workflows.listing():
        assert w["report"]["key"] in workflows.REPORT_TITLES
        for it in w["items"]:
            if it["kind"] == "calc":
                assert it["key"] in STEPS and it["opens"] in JS                     # a step of the project, with its screen
            elif it["kind"] == "screen":
                assert it["opens"] in views, it                                      # a screen the program draws
            else:
                assert it["opens"].startswith("tool:") and toolbox.get(it["opens"][5:])   # a tool in the toolbox
            for n in it["needs"]:
                assert n in workflows.CALCS
    assert workflows.KEYS == ("explore", "measure", "flow", "farm", "impact", "compare", "own")


def test_the_workflows_are_the_home_cards():
    tasks = JS[JS.index("const TASKS = ["):JS.index("function needPanel")]
    cards = re.findall(r"\{ key: '([a-z]+)', icon: '[a-z]+', ws: '[A-Za-z]+', title: '([^']+)', text: '([^']+)'", tasks)
    assert [(k, t) for k, t, _ in cards] == [(w["key"], w["title"]) for w in workflows.WORKFLOWS[:6]]
    assert [x for _, _, x in cards] == [w["text"] for w in workflows.WORKFLOWS[:6]]      # the same words on the card and in the guide


def test_a_calculation_an_item_needs_comes_first_and_run_workflow_runs_only_what_is_missing(tmp_path, monkeypatch):
    real = socket.socket.connect
    monkeypatch.setattr(socket.socket, "connect", lambda self, addr: (_ for _ in ()).throw(OSError("offline"))
                        if isinstance(addr, tuple) and addr[0] not in ("127.0.0.1", "::1") else real(self, addr))
    p = demos.create("zambia-mpika", tmp_path / "Mpika", log=quiet)
    assert workflows.chosen(p) == "measure"                                          # a demonstration opens on what it shows
    assert workflows.calculations(p, "impact") == ["data", "map", "layout", "environment"]
    assert workflows.calculations(p, "farm") == list(workflows.CALCS)
    assert workflows.calculations(p, "flow") == ["data", "longterm", "map", "compare"]
    g = workflows.guide(p, "impact")
    assert [(i["key"], i["first"]) for i in g["items"][:3]] == [("data", True), ("map", True), ("layout", False)]
    assert g["todo"] == ["data", "map", "layout", "environment"] and g["report"]["title"] == "Environmental and permitting evidence"
    ran = workflows.run(p, "measure", log=quiet)
    assert ran == ["data", "longterm"] and workflows.todo(p, "measure") == []           # nothing left: no report is built
    assert p.result("pack") is None and p.result("map") is None
    assert workflows.run(p, "measure", log=quiet) == []                               # run again only on request
    prog = workflows.progress(p, "measure")
    assert (prog["up_to_date"], prog["total"]) == (2, 2)


def test_choosing_a_workflow_puts_nothing_out_of_date(run_demo):
    p = run_demo
    before = {s: p.status(s) for s in STEPS}
    marks = {s: (p.result(s) or {}).get("inputs") for s in STEPS}
    for key in workflows.KEYS:
        workflows.choose(p, key, ["data", "scenarios"] if key == "own" else None)
        assert {s: p.status(s) for s in STEPS} == before and {s: p.inputs(s) for s in marks if marks[s]} == {s: m for s, m in marks.items() if m}
    assert [i["key"] for i in workflows.guide(p, "own")["items"]] == ["data", "scenarios"]
    workflows.choose(p, "compare")
    with pytest.raises(workflows.WorkflowError):
        workflows.choose(p, "nowhere")


def test_a_tool_opened_from_a_project_starts_with_its_files(run_demo):
    p = run_demo
    noise = workflows.prefill(p, "noise")
    assert Path(noise["turbines"]).is_file() and Path(noise["homes"]).is_file()
    assert noise["hub_m"] == p.s["layout"]["hub_m"] and noise["rotor_m"] == p.s["layout"]["rotor_m"]
    assert workflows.prefill(p, "decision_record")["project"] == str(p.folder)       # no longer asks for the open project's folder
    assert Path(workflows.prefill(p, "instrument_diagnostics")["timeseries"]).is_file()
    assert Path(workflows.prefill(p, "generation_vs_demand")["generation"]).is_file()
    assert Path(workflows.prefill(p, "mast")["data"]).is_dir()
    for t in toolbox.tools():                                                         # only inputs the tool has, and only what exists
        vals = workflows.prefill(p, t.key)
        assert set(vals) <= {q.key for q in t.params}
        for q in t.params:
            if q.kind in ("file", "folder") and q.key in vals:
                assert Path(vals[q.key]).exists()


def test_the_command_line_and_the_assistant_list_the_workflows(run_demo, capsys):
    from bohemian_wind import mcp
    from bohemian_wind.__main__ import main
    assert main(["workflows"]) == 0
    out = capsys.readouterr().out
    assert all(w["title"] in out for w in workflows.WORKFLOWS)
    assert main(["workflows", str(run_demo.folder)]) == 0
    assert "calculations up to date" in capsys.readouterr().out
    import json
    listed = json.loads(mcp.call("list_workflows", {}))
    assert [w["key"] for w in listed["workflows"]] == list(workflows.KEYS)
    assert json.loads(mcp.call("list_workflows", {"folder": str(run_demo.folder)}))["key"] == workflows.chosen(run_demo)


def test_the_application_keeps_the_workflow_and_runs_only_what_it_needs(tmp_path, monkeypatch):
    """Parts 2 and 3: the guide's choice is kept in the project file; a project from a home card takes its workflow;
    Run workflow starts only the missing calculations; the screen offers Run workflow, then Create a report."""
    import time
    from bohemian_wind.app import server
    monkeypatch.setattr(server, "projects_home", lambda: tmp_path / "projects")
    monkeypatch.setattr(server, "CONFIG", tmp_path / "config.json")
    app = server.App()
    st = app.project_action({"action": "new", "name": "From a card", "workflow": "impact"})
    assert st["project"]["workflow"]["key"] == "impact"
    assert st["project"]["workflow"]["todo"] == ["data", "map", "layout", "environment"]        # what it needs, the wind first
    st = app.set_workflow({"workflow": "measure"})
    assert st["project"]["workflow"]["key"] == "measure" and st["app"]["workflows"][1]["key"] == "measure"
    with pytest.raises(Exception):
        app.set_workflow({"workflow": "nowhere"})
    app.project_action({"action": "close"})
    st = app.project_action({"action": "demo", "site": "zambia-mpika"})
    assert st["project"]["workflow"]["key"] == "measure" and st["project"]["workflow"]["todo"] == ["data", "longterm"]
    job = app.run_workflow({"workflow": "measure"})
    assert job["steps"] == ["data", "longterm"]
    for _ in range(600):
        if app.jobs[job["id"]].status != "running":
            break
        time.sleep(0.1)
    assert app.jobs[job["id"]].status == "done"
    g = app.state()["project"]["workflow"]
    assert g["todo"] == [] and (g["progress"]["up_to_date"], g["progress"]["total"]) == (2, 2)
    with pytest.raises(Exception, match="up to date"):
        app.run_workflow({"workflow": "measure"})
    assert app.run_workflow({"workflow": "measure", "again": True})["steps"] == ["data", "longterm"]
    guide = JS[JS.index("function guidePanel"):JS.index("function renderInspector")]
    home = JS[JS.index("function viewHome"):JS.index("const OV = ")]
    for part in ('data-act="run-workflow"', 'data-act="create-report"', 'data-act="run-workflow-again"', "Optional, never a step", "It never builds a report"):
        assert part in guide
    assert "Run all six steps" not in JS and "Run workflow" in home and "prog.up_to_date} of ${prog.total} calculation" in home


def test_calculated_is_not_settled_at_kagbeni(tmp_path, monkeypatch):
    """Part 4 on the steepest demonstration: every calculation up to date, and its open points in plain sight: the
    homes over the flicker limit, the linear wind map outside its range, the loose long-term reference, the eight
    months, and the site topics nobody has checked. The caution under the P50 is the most serious one."""
    from bohemian_wind import review
    real = socket.socket.connect
    monkeypatch.setattr(socket.socket, "connect", lambda self, addr: (_ for _ in ()).throw(OSError("offline"))
                        if isinstance(addr, tuple) and addr[0] not in ("127.0.0.1", "::1") else real(self, addr))
    p = demos.create("nepal-kagbeni", tmp_path / "Kagbeni", log=quiet)
    for step in workflows.CALCS:
        p.run(step, log=quiet)
    o = review.overview(p)
    pts = [t for s in o["open_points"] for t in s["points"]]
    text = " ".join(pts)
    fl = p.result("environment")["flicker"]["over_limit"]
    assert fl > 0 and f"{fl:,} of {p.result('environment')['flicker']['n_receptors']:,} homes are over a shadow flicker limit in the worst case" in text
    assert "outside its range" in text and "r squared 0.04" in text and "Only 8 of the 12 calendar months" in text
    unknown = [x for x in o["open_points"] if x["key"] == "explore"][0]["points"]
    assert sum(": unknown." in t for t in unknown) >= 6                             # the topics nobody has checked
    design = [x for x in o["open_points"] if x["key"] == "design"][0]["points"]
    assert "outside its range" in design[0]                                           # the most serious first
    assert len(pts) == len(set(pts))                                                  # a repeated warning counted once
    assert "outside its range" in o["energy_caution"]
    g = workflows.guide(p, "flow")
    assert g["progress"]["up_to_date"] == g["progress"]["total"] - 1                  # the model comparison has not run yet
