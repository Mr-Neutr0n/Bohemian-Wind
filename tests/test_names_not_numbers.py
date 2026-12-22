"""Calculations are called by their names (doc: workflows by goal). No screen, message or report sends a user to "step 4":
there is no step 4 in sight any more. Keys, file names and commands are unchanged."""
import ast
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import bohemian_wind  # noqa: E402
from bohemian_wind import assumptions, project  # noqa: E402

ROOT = Path(bohemian_wind.__file__).parent
NUMBERED = re.compile(r"\bsteps?\s+[1-6]\b|\bstep [1-6]'s\b|\bsix steps\b|\bstep \d of \d\b"
                      r"|\b[1-6]\. (Mast data|Long-term correction|Wind map|Layout and energy|Noise and|Environmental and)", re.I)


def test_no_string_a_user_reads_names_a_step_by_its_number():
    found = []
    for f in sorted(ROOT.rglob("*.py")):
        tree = ast.parse(f.read_text(encoding="utf-8"))
        told = {id(n.value) for n in ast.walk(tree) if isinstance(n, ast.Expr)}                 # docstrings are for developers
        for n in ast.walk(tree):
            if isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in told and NUMBERED.search(n.value):
                found.append(f"{f.relative_to(ROOT)}:{n.lineno}: {n.value.strip()[:90]}")
    for f in (*(ROOT / "app" / "static").glob("*.js"), *(ROOT / "app" / "static").glob("*.html"), *(ROOT / "pilot_static").glob("*.*")):
        for i, line in enumerate(f.read_text(encoding="utf-8").splitlines(), 1):
            code = re.sub(r"(^|\s)//.*$", "", line)
            if NUMBERED.search(code):
                found.append(f"{f.name}:{i}: {code.strip()[:90]}")
    assert not found, "\n".join(found)


def test_one_name_for_each_calculation_and_the_keys_stay():
    assert tuple(project.STEP_NAMES) == project.STEPS == ("data", "longterm", "map", "layout", "environment", "pack")
    for k, name in project.STEP_NAMES.items():
        assert assumptions.STEP_TITLES[k] == name and not re.match(r"\d", name)
    js = (ROOT / "app" / "static" / "app.js").read_text(encoding="utf-8")
    block = js[js.index("  const STEP = {"):js.index("  const ORDER = ")]
    for k, name in project.STEP_NAMES.items():
        assert re.search(rf"\b{k}: {{ title: '{name}'", block), k                               # the screen's names are the same ones
    assert not re.search(r"STEP\[[^\]]+\]\.n\b|\bm\.n\}", js)
