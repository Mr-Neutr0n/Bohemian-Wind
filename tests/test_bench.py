"""The performance numbers anyone can repeat (S09): measured on this computer, kept with its description."""
from __future__ import annotations

import json

from bohemian_wind import bench


def test_the_quick_bench_times_start_up_and_the_measurement_step_and_says_what_it_ran_on(tmp_path):
    rec = bench.run(quick=True, keep=tmp_path / "work", log=lambda m: None)
    s = rec["seconds"]
    assert 0 < s["start_to_first_page"] <= s["start_to_first_state"] < 60
    assert s["make_demo_project"] > 0 and s["step_data"] > 0 and "step_map" not in s
    assert rec["records_per_second"] > 0 and rec["computer"]["cores"] >= 1 and rec["computer"]["python"]
    assert rec["peak_memory_mb"] is None or rec["peak_memory_mb"] > 10
    assert any("Quick" in n for n in rec["notes"]) and "bankable" in rec["notice"]
    out = bench.text(rec)
    assert "start to first page" in out and "mast records per second" in out
    json.dumps(rec)                                                        # what is written to the file
    assert (tmp_path / "work" / "Bench demonstration" / "project.json").exists()
