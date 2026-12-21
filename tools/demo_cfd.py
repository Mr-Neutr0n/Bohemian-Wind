"""Run the CFD wind map of one demonstration and keep what the program needs to show it.

Usage: python tools/demo_cfd.py KEY OUT_DIR
Builds the demonstration from bohemian_wind/demo_sites/KEY in a scratch folder, runs steps 1 and 2 from its own
files, then step 3 with the CFD engine (OpenFOAM, quick 200 m cells; OpenFOAM must be installed and is run as a
separate program). Copies cfd.npz, cfd.json and cfd_key.json to OUT_DIR/KEY/cfd, ready to be put beside the
demonstration's other files. Takes hours.
"""
import json
import shutil
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from bohemian_wind import demos  # noqa: E402


def main(key: str, out_dir: str) -> int:
    work = Path(tempfile.mkdtemp(prefix="bw-demo-cfd-"))
    p = demos.create(key, work / key, log=print)
    for step in ("data", "longterm"):
        p.run(step, log=print)
    p.s["map"].update(engine="cfd", cfd_resolution="quick")
    p.save()
    t0 = time.time()
    p.run("map", log=lambda m: print(m, flush=True))
    dest = Path(out_dir) / key / "cfd"
    dest.mkdir(parents=True, exist_ok=True)
    for name in ("cfd.npz", "cfd.json", "cfd_key.json"):
        shutil.copy2(p.folder / "cfd" / name, dest / name)
    r = p.result("map")
    (dest / "run.json").write_text(json.dumps({"key": key, "hours": round((time.time() - t0) / 3600, 2),
                                                "min_ws": r.get("min_ws"), "max_ws": r.get("max_ws"), "height_m": r.get("height_m")}, indent=1),
                                   encoding="utf-8")
    print(f"CFD for {key} kept in {dest}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1], sys.argv[2]))
