"""Decide: the evidence lines of a project and its one-page decision record."""
from __future__ import annotations

from pathlib import Path

from .. import decide
from .. import evidence as ev
from . import Param, Tool, ToolError, register

PROJECT = Param("project", "Project folder", "folder", required=True, help="A Bohemian Wind project (the folder with project.json).")


def open_project(folder):
    from ..project import Project, ProjectError  # noqa: PLC0415
    try:
        return Project.open(folder)
    except ProjectError as e:
        raise ToolError(str(e)) from e


def _example(folder: Path) -> dict:
    from .. import demo  # noqa: PLC0415
    p = demo.open_or_create(folder / "Demo Ridge")
    if not p.result("data"):
        p.run("data", log=lambda m: None)
    return {"project": str(p.folder)}


def run_record(a: dict, out: Path, log) -> dict:
    from ..project import ProjectError  # noqa: PLC0415
    p = open_project(a["project"])
    said = {}
    for part in str(a.get("confirmed") or "").replace(";", ",").split(","):
        if part.strip():
            if ":" not in part and "=" not in part:
                raise ToolError(f"A confirmation reads 'topic: absent' or 'topic: present'; {part.strip()!r} does not.")
            k, v = part.replace("=", ":").split(":", 1)
            said[k.strip().lower().replace(" ", "_")] = {"state": v.strip().lower(), "by": a.get("confirmed_by") or "",
                                                         "date": a.get("confirmed_date") or "", "note": a.get("confirmed_note") or ""}
    try:
        if said:
            p.update("evidence", said)
        decision = {k: a.get(k2) for k, k2 in (("decision", "decision"), ("by", "decided_by"), ("date", "decided_date"), ("review", "next_review"))
                    if a.get(k2)}
        rec = decide.record(p, str(a.get("question") or ""), decision or None)
    except (ProjectError, ev.EvidenceError) as e:
        raise ToolError(str(e)) from e
    (out / "decision_record.html").write_text((p.folder / rec["file"]).read_text(encoding="utf-8"), encoding="utf-8")
    c, lines = rec["counts"], rec["lines"]
    return {
        "headline": f"{len(lines)} topics: {c[ev.PRESENT]} confirmed present, {c[ev.ABSENT]} confirmed absent, {c[ev.NONE_MAPPED]} none mapped, "
                    f"{c[ev.CONFLICTING]} conflicting, {c[ev.UNKNOWN]} unknown. The record is one page.",
        "tiles": [{"k": s.capitalize(), "v": str(c[s]), "s": ev.MEANING[s]} for s in ev.STATES],
        "tables": [{"title": "What is known", "head": ["Topic", "State", "Found", "Confidence", "Source"],
                    "rows": [[x["topic"], x["state"], "" if x["count"] is None else x["count"], x["confidence"], x["source"]] for x in lines],
                    "note": "'None mapped' means the source holds none: it does not confirm that none is there."},
                   {"title": "The figures", "head": ["Figure", "Value", "From"], "rows": [list(f) for f in rec["facts"]]}],
        "cautions": rec["open"][:12],
        "notes": ["There is no overall score: a score hides which line is weak.",
                  f"The record is also kept in the project: {rec['file']}."],
        "files": [{"file": "decision_record.html", "what": "One page: the question, the figures, the evidence, what is open, the decision"}],
        "data": {"counts": c, "lines": lines, "open": rec["open"]}, "models_used": [],
    }


register(Tool(
    "decision_record", "Evidence and decision record", "Decide",
    "What a project knows, topic by topic (confirmed, none mapped, conflicting, unknown), and a one-page record for the decision.",
    [PROJECT, Param("question", "The question being decided", "text"),
     Param("confirmed", "What a person has checked", "text",
           help="For example 'aviation: absent, protected: present'. Topics: " + ", ".join(decide.TOPIC_KEYS) + ". Kept in the project."),
     Param("confirmed_by", "Checked by", "text"), Param("confirmed_date", "Checked on", "text"),
     Param("confirmed_note", "How it was checked", "text"),
     Param("decision", "The decision", "text", advanced=True), Param("decided_by", "Decided by", "text", advanced=True),
     Param("decided_date", "Date of the decision", "text", advanced=True), Param("next_review", "Next review", "text", advanced=True)],
    run_record, gives="An evidence line for every topic and a one-page decision record, kept in the project.", label="Experimental",
    example=_example))
