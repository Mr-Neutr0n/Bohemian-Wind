"""Ask Bohemian (U8): answers from the run record only.

Fixed before the first run:
  1. every figure it quotes names the run it comes from, and its numbers are the run's own;
  2. it cannot change a number: no question changes any file or result of the project;
  3. a change is a proposal, made only when approved (through the scenario commands), and the original stays;
  4. "Evidence insufficient" is given where no withheld measurement or no data exists, with what would settle it;
  5. it works with no model; a local model only chooses the kind of question; an address off this computer is refused.
Run: python -m pytest tests/test_assistant.py -q"""
import http.server
import json
import sys
import threading
from datetime import date
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

pytest.importorskip("py_wake")

from bohemian_wind import assistant, demo, layouts  # noqa: E402

quiet = lambda m: None  # noqa: E731


@pytest.fixture(scope="module")
def project(tmp_path_factory):
    p = demo.create(tmp_path_factory.mktemp("demo") / "Demo Ridge", today=date(2026, 11, 18))
    for step in ("data", "longterm", "map", "layout", "environment"):
        p.run(step, log=quiet)
    return p


def files_of(p):
    return {str(f.relative_to(p.folder)): (f.stat().st_size, f.stat().st_mtime_ns) for f in p.folder.rglob("*") if f.is_file()}


def test_answers_quote_the_run_and_change_nothing(project):
    p = project
    before, lay = files_of(p), p.result("layout")
    run = f"layout run {lay['at']}"
    t07 = next(q for q in lay["positions"] if q["id"] == "T07")
    r = assistant.ask(p, "Why is T07 producing less?")
    assert r["intent"] == "turbine_low" and all(f["run"] == run for f in r["figures"])
    assert f"{t07['p50_mwh']:,.0f} MWh" in r["figures"][0]["text"] and f"{t07['free_ws']:.2f} m/s" in r["figures"][1]["text"]
    r = assistant.ask(p, "What if I remove T07?")
    assert r["intent"] == "remove" and r["proposal"]["remove"] == ["T07"] and "Nothing runs until you approve" in r["proposal"]["says"]
    for q in ("How much energy does the layout give?", "Which homes are over the noise level?", "What am I missing?",
              "Is my mast representative of the site?", "Which parcels should I prioritise?", "Tell me a joke"):
        assistant.ask(p, q)
    assert files_of(p) == before and p.result("layout") == lay                         # nothing changed by asking


def test_evidence_insufficient_where_nothing_was_withheld(project):
    r = assistant.ask(project, "Which model did best against my second mast?")
    assert r["insufficient"] and r["answer"].startswith("Evidence insufficient") and "second mast" in r["would_settle"]
    assert any("Experimental" in f["text"] for f in r["figures"])
    assert assistant.ask(project, "Which parcels should I prioritise?")["insufficient"]
    r = assistant.ask(project, "Tell me a joke")
    assert r["intent"] == "none" and "Why is T07 producing less?" in r["answer"]


def test_the_noise_proposal_names_the_turbines_nearest_the_homes_over_the_level(project):
    env = project.result("environment")
    level = 35.0
    homes = [h for h in env["noise"]["receptors"] if h["level_dba"] > level]
    r = assistant.ask(project, f"What if I remove every turbine above {level:g} dB(A) at the nearest home?")
    if homes:
        assert r["proposal"]["remove"] == sorted({h["nearest_turbine"] for h in homes})
        assert r["figures"][0]["run"] == f"environment run {env['at']}"
    else:
        assert r["proposal"] is None


def test_a_proposal_becomes_a_scenario_only_through_the_scenario_commands(project):
    p = project
    r = assistant.ask(p, "What if I remove T03?")
    pr = r["proposal"]
    base = layouts.current(p)
    assert base and not any(d["name"] == pr["new"] for d in layouts.table(p)["drafts"])
    layouts.new_scenario(p, base, pr["new"], pr["remove"])                             # what "Approve" does
    d = next(d for d in layouts.table(p)["drafts"] if d["name"] == pr["new"])
    assert "T03" not in d["turbines"] and d["parent"] == base and layouts.kept(p, base)["figures"]["n_placed"] == 10
    layouts.restore(p, base)


class _Fake(http.server.BaseHTTPRequestHandler):
    def do_POST(self):  # noqa: N802
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        assert "Demo" not in json.dumps(body)                                          # only the question goes out
        out = {"choices": [{"message": {"content": '{"intent": "energy", "turbines": []}'}}]}
        data = json.dumps(out).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *a):
        pass


def test_a_local_model_only_chooses_the_kind_of_question(project):
    srv = http.server.HTTPServer(("127.0.0.1", 0), _Fake)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        url = f"http://127.0.0.1:{srv.server_address[1]}/v1"
        r = assistant.ask(project, "Tell me about the yield", {"url": url, "name": "test"})
        lay = project.result("layout")
        assert r["intent"] == "energy" and "local model" in r["how"] and f"{lay['p50_gwh']:.1f} GWh" in r["figures"][1]["text"]
    finally:
        srv.shutdown()
    with pytest.raises(assistant.AskError):
        assistant.ask(project, "Tell me about the yield", {"url": "https://api.example.com/v1", "name": "x"})
