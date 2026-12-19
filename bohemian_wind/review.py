"""Stage reviews of a project and one consolidated report, in which every figure names the step, the run and the
inputs it comes from.

Four stages, as a developer walks them: Explore (the site), Measure (the wind), Design (the layout), Decide. A stage
is "complete", "complete with open points", "out of date" or "not started": no score, the open points are listed.
The report is one HTML page. Each figure carries its trace: the step that made it, when that step ran, the mark of
the step's inputs (the same mark the provenance record keeps), and the files it read. A figure of a step that is
out of date is shown struck through with the reason, never as if it still stood.
"""
from __future__ import annotations

from datetime import datetime
from html import escape

from . import __version__, decide, provenance
from . import evidence as ev

STAGES = (("explore", "Explore: the site"), ("measure", "Measure: the wind"), ("design", "Design: the layout"), ("decide", "Decide"))
STEP_STAGE = {"data": "measure", "longterm": "measure", "map": "design", "layout": "design", "environment": "design", "pack": "decide"}


def _mark(v) -> str:
    """A short, stable mark of a step's inputs for the page (the full fingerprint is in the provenance record)."""
    import hashlib  # noqa: PLC0415
    import json  # noqa: PLC0415
    return "" if v is None else hashlib.sha256(json.dumps(v, sort_keys=True, default=str).encode()).hexdigest()[:12]


def figures(project) -> list:
    """Every headline figure with its trace: {"label", "value", "text", "step", "ran_at", "inputs_mark", "files", "stale"}."""
    prov = provenance.record(project)["steps"]
    out = []

    def add(step, label, value, text, files=""):
        e, res = prov[step], project.result(step) or {}
        out.append({"label": label, "value": value, "text": text, "step": step, "ran_at": res.get("at"), "inputs_mark": _mark(e.get("inputs_mark")),
                    "input_files": [f"{v['name']} ({v['mark']})" for v in (e.get("input_files") or {}).values()], "files": files,
                    "stale": project.stale_reason(step) or ""})
    d, lt, mp, lay, env = (project.result(s) for s in ("data", "longterm", "map", "layout", "environment"))
    if d:
        clim = project.climate()
        if project.measured(clim):
            add("data", f"Measured mean wind speed at {clim['height_m']:g} m", clim["mean_ws"], f"{clim['mean_ws']:.2f} m/s", d.get("climate", ""))
            add("data", "Valid records", clim.get("recovery_pct"), f"{clim.get('recovery_pct') or 0:.1f} %", d.get("run_dir", ""))
        else:
            add("data", f"Wind at {clim['height_m']:g} m, not measured ({clim['source']['name']})", clim["mean_ws"], f"{clim['mean_ws']:.2f} m/s", d.get("climate", ""))
    if lt and lt.get("long_term"):
        add("longterm", "Long-term mean wind speed", lt["long_term"], f"{lt['long_term']:.2f} m/s (factor {lt.get('factor', 1):.3f}"
            + ("" if lt.get("applied") is not False else ", not applied") + ")", "longterm/longterm.json")
    if mp:
        add("map", f"Wind map at {mp.get('height_m', 0):g} m", mp.get("max_ws"), f"{mp.get('min_ws', 0):.1f} to {mp.get('max_ws', 0):.1f} m/s", mp.get("map", ""))
    if lay:
        add("layout", "Installed capacity", lay["capacity_mw"], f"{lay['n_placed']} turbines, {lay['capacity_mw']:.1f} MW", "layout/turbines.csv")
        add("layout", "Wake loss", lay["wake_loss_pct"], f"{lay['wake_loss_pct']:.1f} %", "layout/layout.json")
        if lay.get("uncertainty"):
            add("layout", "Net energy, P50", lay["p50_gwh"], f"{lay['p50_gwh']:.1f} GWh a year", "layout/layout.json")
            add("layout", "P90, 10-year average", lay["uncertainty"]["p90_10_year"], f"{lay['uncertainty']['p90_10_year']:.1f} GWh a year", "layout/layout.json")
        else:
            g = lay["range"]
            add("layout", "Net energy, indication (no wind measured)", lay["p50_gwh"],
                f"about {lay['p50_gwh']:.0f} GWh a year, range {g['low_gwh']:.0f} to {g['high_gwh']:.0f}", "layout/layout.json")
    if env:
        add("environment", "Homes over the noise level", env["noise"]["over_limit"], f"{env['noise']['over_limit']:,} of {env['noise']['n_receptors']:,}", "environment/")
        add("environment", "Homes over a shadow flicker limit", env["flicker"]["over_limit"], f"{env['flicker']['over_limit']:,} of {env['flicker']['n_receptors']:,}", "environment/")
    return out


def stages(project, lines: list | None = None, figs: list | None = None) -> list:
    lines = decide.lines(project) if lines is None else lines
    figs = figures(project) if figs is None else figs
    out = []
    for key, title in STAGES:
        steps = [s for s, st in STEP_STAGE.items() if st == key]
        opens, done, stale = [], [], []
        for s in steps:
            if project.result(s):
                (stale if project.stale_reason(s) else done).append(s)
                if project.stale_reason(s):
                    opens.append(f"Step '{s}' is out of date: {project.stale_reason(s)}")
        if key == "explore":
            mine = [x for x in lines if x["key"] != "wind"]
            started = any(x["state"] != ev.UNKNOWN for x in mine)
            opens += [f"{x['topic']}: {x['state']}." for x in ev.weakest(mine)]
            state = "not started" if not started else "complete with open points" if opens else "complete"
        elif key == "decide":
            rec = (project.folder / "decision" / "decision_record.html").is_file()
            if not rec:
                opens.append("No decision record has been written yet.")
            if project.result("pack") is None:
                opens.append("The permitting pack has not been built" + ("" if not project.result("data") or project.measured() else " (it needs a measured wind)") + ".")
            state = "not started" if not rec and not project.result("pack") else "complete with open points" if opens else "complete"
        else:
            if key == "measure" and project.result("data"):
                if not project.measured():
                    opens.append("No wind was measured at the site: everything downstream is an indication.")
                elif not (project.result("longterm") or {}).get("long_term"):
                    opens.append("No long-term correction has been made.")
            for s in done:
                r = project.result(s)
                opens += [str(w) for w in (r.get("warnings") or [])[:3]] + [str(c) for c in (r.get("cautions") or [])[:3]]
            missing = [s for s in steps if not project.result(s) and not (s == "longterm" and project.result("data") and not project.measured())]
            if done and missing:
                opens.append("Not run yet: " + ", ".join(missing) + ".")
            state = "not started" if not done and not stale else "out of date" if stale and not done else "complete with open points" if opens else "complete"
        out.append({"key": key, "title": title, "state": state, "open": list(dict.fromkeys(opens)),
                    "figures": [f for f in figs if STEP_STAGE.get(f["step"]) == key]})
    return out


def report(project, made: datetime | None = None) -> dict:
    """Write reports/consolidated_report.html; returns {"file", "stages", "figures", "lines"}."""
    from .project import APP_NOTICE  # noqa: PLC0415
    made = made or datetime.now()
    lines, figs = decide.lines(project), figures(project)
    st = stages(project, lines, figs)
    e = lambda v: escape(str(v if v is not None else ""))  # noqa: E731
    colour = {"complete": "#1d6f5c", "complete with open points": "#8a6d1a", "out of date": "#a33a2a", "not started": "#666"}
    parts = []
    for s in st:
        rows = "".join(f"<tr><td>{e(f['label'])}</td><td>{'<s>' if f['stale'] else '<b>'}{e(f['text'])}{'</s>' if f['stale'] else '</b>'}"
                       f"{'<br><small>out of date: ' + e(f['stale']) + '</small>' if f['stale'] else ''}</td>"
                       f"<td><small>step {e(f['step'])}, run {e(f['ran_at'])}<br>inputs {e(f['inputs_mark']) or 'not marked'}"
                       f"{'<br>read: ' + e('; '.join(f['input_files'])) if f['input_files'] else ''}{'<br>in: ' + e(f['files']) if f['files'] else ''}</small></td></tr>"
                       for f in s["figures"])
        parts.append(f"<h2>{e(s['title'])} <span style='color:{colour[s['state']]};font-weight:600'>· {e(s['state'])}</span></h2>"
                     + (f"<table><tr><th>Figure</th><th>Value</th><th>Where it comes from</th></tr>{rows}</table>" if rows else "")
                     + ("<ul>" + "".join(f"<li>{e(o)}</li>" for o in s["open"]) + "</ul>" if s["open"] else "<p class='small'>No open points recorded.</p>"))
    ev_rows = "".join(f"<tr><td>{e(x['topic'])}</td><td>{e(x['state'])}{' (' + format(x['count'], ',') + ')' if x.get('count') else ''}</td><td>{e(x['confidence'])}</td>"
                      f"<td>{e(x['source'])}</td><td>{e(x['note'])}</td></tr>" for x in lines)
    html = f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><title>{e(project.s['name'])}: consolidated report</title>
<style>body{{font:13px/1.45 system-ui,Segoe UI,Arial,sans-serif;color:#1b1f24;max-width:980px;margin:24px auto;padding:0 20px}}
h1{{font-size:21px;margin:0 0 2px}}h2{{font-size:15px;margin:22px 0 6px}}table{{border-collapse:collapse;width:100%}}
td,th{{border-bottom:1px solid #ddd;padding:5px 8px;text-align:left;vertical-align:top}}small,.small{{color:#555;font-size:12px}}
.notice{{border:1px solid #c9b26a;background:#fbf6e3;padding:8px 10px;margin:12px 0}}s{{color:#888}}</style></head><body>
<h1>{e(project.s['name'])}: consolidated report</h1><div class="small">Written {made:%d %B %Y, %H:%M} by Bohemian Wind {e(__version__)}. Stage by stage, with the trace of every figure.</div>
<div class="notice">{e(APP_NOTICE)}</div>
{''.join(parts)}
<h2>What is known about the site</h2>
<table><tr><th>Topic</th><th>State</th><th>Confidence</th><th>Source</th><th>Note</th></tr>{ev_rows}</table>
<p class="small">"None mapped" means the source holds none: it is not a confirmation that none is there. There is no overall score.</p>
<h2>How to check a figure</h2>
<p class="small">Each figure names its step and the mark of that step's inputs. The same marks are in the project's provenance record. A step whose
inputs are unchanged gives the same figures when run again: bohemian-wind run "{e(project.folder.name)}" &lt;step&gt;.</p>
</body></html>"""
    path = project.path("reports", "consolidated_report.html")
    path.write_text(html, encoding="utf-8")
    return {"file": project.rel(path), "stages": st, "figures": figs, "lines": lines}
