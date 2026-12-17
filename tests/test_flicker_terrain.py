"""Terrain in shadow flicker, and the noise map that follows the terrain corrections.
Run: python -m pytest tests/test_flicker_terrain.py -q"""
import csv
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from bohemian_wind import terrain as tr  # noqa: E402
from bohemian_wind.environment import flicker, noise  # noqa: E402

LAT, LON = 0.0, 36.6                     # on the equator: the morning sun stands in the east
HUB, ROTOR = 120.0, 160.0
T = [{"id": "T1", "x": 0.0, "y": 0.0}]
HOME = [{"name": "H1", "x": -500.0, "y": 0.0}]   # 500 m west of the turbine: flicker on mornings round the equinoxes
DAYS = range(60, 110)                    # March and April: enough to see it, quick to run


def grid(fn):
    return tr.from_function(lambda x, y: 1500.0 + fn(x) + 0 * y, LAT, LON, half_km=4, res=20, source="invented")


def hours(g, hides, **kw):
    return flicker.at_receptors(g, T, HOME, HUB, ROTOR, 2027, days=DAYS, terrain_hides=hides, **kw)


def test_flat_ground_hides_nothing():
    g = grid(lambda x: 0 * x)
    plain, hills = hours(g, False), hours(g, True)
    r = hills["receptors"][0]
    assert plain["receptors"][0]["hours_per_year"] > 1
    assert r["hours_per_year"] == plain["receptors"][0]["hours_per_year"] == r["hours_per_year_without_terrain"]
    assert hills["terrain"]["homes_with_minutes_hidden"] == 0 and hills["terrain_hides"] is True
    assert "terrain leaves the sun in view" in hills["method"] and "hills ignored" in plain["method"]


def test_a_ridge_between_home_and_turbine_takes_every_minute():
    # 250 m high, half way: above the line from the window to the top of the rotor (about 100 m there)
    g = grid(lambda x: 250.0 * np.exp(-((x + 250.0) / 60.0) ** 2))
    r = hours(g, True)["receptors"][0]
    assert r["hours_per_year"] == 0 and r["hours_per_year_without_terrain"] > 1


def test_a_hill_behind_the_turbine_matters_only_when_it_is_high():
    low = hours(grid(lambda x: 20.0 * np.exp(-((x - 800.0) / 150.0) ** 2)), True)["receptors"][0]
    high = hours(grid(lambda x: 400.0 * np.exp(-((x - 800.0) / 150.0) ** 2)), True)["receptors"][0]
    assert low["hours_per_year"] == low["hours_per_year_without_terrain"]
    assert high["hours_per_year"] < 0.5 * high["hours_per_year_without_terrain"]


def test_sun_hidden_against_the_geometry():
    # a ridge 200 m high, 1,000 m east of the eye: the sun due east is hidden below atan(198 / 1000) = 11.2 degrees
    g = tr.from_function(lambda x, y: 1500.0 + np.where(np.abs(x - 1000.0) < 30.0, 200.0, 0.0) + 0 * y, LAT, LON,
                         half_km=4, res=10)
    elev = np.radians([5.0, 10.5, 11.9, 20.0])
    sun = np.column_stack([np.cos(elev), np.zeros(4), np.sin(elev)])
    assert flicker.sun_hidden(g, 0.0, 0.0, 1502.0, sun).tolist() == [True, True, False, False]
    west = sun * np.array([-1.0, 1.0, 1.0])      # the other way: nothing but flat ground to the edge
    assert not flicker.sun_hidden(g, 0.0, 0.0, 1502.0, west).any()
    assert not flicker.sun_hidden(g, 0.0, 0.0, 1800.0, sun).any()     # an eye above every hill


def test_the_expected_case_and_the_budget_follow_the_hills():
    exp = {"centres": [90.0], "freq": [1.0], "run": 1.0, "sunshine": 1.0}     # wind from the east: the rotor faces the home
    flat = hours(grid(lambda x: 0 * x), True, expected=exp, budget_hours=0.5)
    ridge = hours(grid(lambda x: 250.0 * np.exp(-((x + 250.0) / 60.0) ** 2)), True, expected=exp, budget_hours=0.5)
    assert flat["receptors"][0]["expected_hours_per_year"] > 1 and flat["budget"]["homes_over"] == 1
    assert ridge["receptors"][0]["expected_hours_per_year"] == 0 and ridge["budget"]["homes_over"] == 0


def test_the_noise_map_agrees_with_the_homes():
    g = tr.from_function(lambda x, y: 1500.0 - 150.0 * np.exp(-((x - 750.0) / 400.0) ** 2) + 0 * y, -1.9, 36.6, half_km=3, res=20)
    turbines = [{"id": "T1", "x": 0.0, "y": 0.0}, {"id": "T2", "x": 0.0, "y": 600.0}]
    homes = [{"name": f"H{i}", "x": x, "y": y} for i, (x, y) in enumerate([(1500.0, 0.0), (900.0, 300.0), (-1200.0, -800.0)])]
    rows = noise.at_receptors(g, turbines, homes, HUB, 105.0, terrain_corrections_on=True, rotor_m=ROTOR)["receptors"]
    m = noise.on_grid(g, turbines, HUB, 105.0, terrain_corrections_on=True, rotor_m=ROTOR)
    for r in rows:
        h = next(q for q in homes if q["name"] == r["name"])
        assert float(g.sample(h["x"], h["y"], m)) == pytest.approx(r["level_dba_precise"], abs=0.3)
    plain = noise.on_grid(g, turbines, HUB, 105.0)
    assert (m - plain).max() > 2.5                                   # the valley's +3 dB reaches the map
    flat = tr.from_function(lambda x, y: 1500.0 + 0 * x, -1.9, 36.6, half_km=3, res=20)
    assert np.abs(noise.on_grid(flat, turbines, HUB, 105.0, terrain_corrections_on=True, rotor_m=ROTOR)
                  - noise.on_grid(flat, turbines, HUB, 105.0)).max() < 0.15
    with pytest.raises(ValueError):
        noise.on_grid(g, turbines, HUB, 105.0, terrain_corrections_on=True)


def test_project_settings_and_earlier_projects(tmp_path):
    pytest.importorskip("py_wake")
    from datetime import date

    from bohemian_wind import demo
    from bohemian_wind.project import Project
    p = demo.create(tmp_path / "Demo Ridge", today=date(2026, 11, 18))
    for step in ("data", "longterm", "map", "layout", "environment"):
        p.run(step, log=lambda m: None)
    before = p.result("environment")["flicker"]
    p.update("environment", {"terrain_flicker": True})
    assert p.status("environment") == "stale"
    p.run("environment", log=lambda m: None)
    fl = p.result("environment")["flicker"]
    assert fl["terrain_hides"] is True and fl["terrain"]["over_limit_without_terrain"] == before["over_limit"]
    assert fl["over_limit"] <= before["over_limit"]
    with open(p.folder / "environment" / "flicker_at_homes.csv", encoding="utf-8") as fh:
        head = next(csv.reader(fh))
    assert head[-2:] == ["hours_per_year_without_terrain", "over_limit_without_terrain"]
    # off again: back to the earlier settings, so the earlier mark holds; and a project from before the settings existed
    p.update("environment", {"terrain_flicker": False})
    p.run("environment", log=lambda m: None)
    s = p.s["environment"]
    s.pop("terrain_flicker", None)
    s.pop("terrain_corrections", None)
    p.save()
    assert Project.open(p.folder).status("environment") == "done"
