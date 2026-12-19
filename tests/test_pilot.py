"""The browser pilot of the site check: its limits, its answer, and the boundary going on into the desktop program.
Run: python -m pytest tests/test_pilot.py -q"""
import json
import sys
import threading
import urllib.error
import urllib.request
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from bohemian_wind import pilot  # noqa: E402

D = 1 / 111.0
RING = [[-5 - 2 * D, 35 - 2 * D], [-5 - 2 * D, 35 + 2 * D], [-5 + 2 * D, 35 + 2 * D], [-5 + 2 * D, 35 - 2 * D]]


def test_the_answer_and_the_boundary_survives_the_transfer_to_the_desktop_program(tmp_path):
    r = pilot.check({"ring": RING, "name": "Trial site"}, offline=True)
    assert "assumption" in r["headline"] and r["offline"] and r["map_png"].startswith("data:image/png;base64,")
    assert "accredited" in r["notice"] and "none mapped" in r["decision_record_html"].lower()
    states = {row[0]: row[1] for row in r["tables"][0]["rows"]}
    assert states["Homes and other buildings"] == "confirmed present" and states["Slope"] == "unknown"
    b = tmp_path / "Trial_site_boundary.geojson"
    b.write_text(r["boundary_geojson"], encoding="utf-8")
    from bohemian_wind.project import Project
    p = Project.create(tmp_path / "From the pilot", "From the pilot", -5.0, 35.0)
    rel = p.attach("boundary", b)                                     # as the user would choose it in step 4
    feats = p.features("boundary")
    assert p.s["layout"]["boundary_file"] == rel and len(feats) == 1 and feats[0].kind == "polygon"
    got = [(round(a, 6), round(o, 6)) for a, o in feats[0].coords[0][:4]]
    assert got == [(round(a, 6), round(o, 6)) for a, o in RING]       # corner for corner
    # GeoJSON in, too
    gj = json.loads(r["boundary_geojson"])
    assert pilot.ring_of({"geojson": gj}) == pilot.ring_of({"ring": RING})


def test_requests_the_pilot_refuses():
    with pytest.raises(pilot.PilotError, match="three corners"):
        pilot.ring_of({"ring": RING[:2]})
    with pytest.raises(pilot.PilotError, match="off the globe"):
        pilot.ring_of({"ring": [[95, 0], [0, 1], [1, 1]]})
    with pytest.raises(pilot.PilotError, match="not a GeoJSON outline"):
        pilot.ring_of({"geojson": {"type": "Point", "coordinates": [0, 0]}})
    big = [[-6, 34], [-6, 36], [-4, 36], [-4, 34]]
    with pytest.raises(pilot.PilotError, match="up to 400"):
        pilot.check({"ring": big}, offline=True)
    now = [1000.0]
    lim = pilot.Limits(per_visitor_hour=2, per_day=3, clock=lambda: now[0])
    lim.take("a"); lim.take("a")
    with pytest.raises(pilot.PilotError, match="within the hour"):
        lim.take("a")
    lim.take("b")
    with pytest.raises(pilot.PilotError, match="today"):
        lim.take("c")
    now[0] += 86401
    lim.take("a")                                                     # a day later the count starts again


def test_the_service_answers_over_http_and_serves_its_own_map_library(monkeypatch):
    monkeypatch.setenv("BW_PILOT_OFFLINE", "1")
    srv = pilot.serve("127.0.0.1", 0)
    port = srv.server_address[1]
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        def get(path):
            with urllib.request.urlopen(f"http://127.0.0.1:{port}{path}", timeout=20) as r:
                return r.status, r.headers, r.read()
        code, head, page = get("/")
        assert code == 200 and b"Not for financing decisions" in page and b"{{" not in page and "frame-ancestors 'none'" in head["Content-Security-Policy"]
        assert get("/static/leaflet/leaflet.js")[2][:200] and get("/static/pilot.js")[0] == 200 and json.loads(get("/healthz")[2])["ok"]
        with pytest.raises(urllib.error.HTTPError) as e:
            get("/static/../pilot.py")
        assert e.value.code == 404

        def post(body):
            req = urllib.request.Request(f"http://127.0.0.1:{port}/api/check", data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
            try:
                with urllib.request.urlopen(req, timeout=60) as r:
                    return r.status, json.loads(r.read())
            except urllib.error.HTTPError as err:
                return err.code, json.loads(err.read())
        code, r = post({"ring": RING, "name": "Over HTTP"})
        assert code == 200 and r["name"] == "Over HTTP" and len(r["tiles"]) == 7
        code, r = post({"ring": RING[:2]})
        assert code == 400 and "three corners" in r["error"]
        for _ in range(pilot.PER_VISITOR_HOUR - 1):                    # refused requests used up no turn
            pilot.Handler.limits.take("127.0.0.1")
        code, r = post({"ring": RING})
        assert code == 429 and "desktop program" in r["error"]
    finally:
        srv.shutdown()
