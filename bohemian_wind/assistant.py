"""Ask Bohemian: questions about a project, answered from its run record.

The assistant is a reader of the project, not a calculator. It answers a question by finding which kind of question
it is (an intent), reading the completed runs that answer it, and quoting their figures with the run they come from.
It never works out a new number in prose and never changes one: anything that would change a result is put forward
as a proposal (a new scenario), which the user approves on the screen before anything runs, and the original stays.
"Evidence insufficient" is an answer it gives, with what would settle the question.

It works with no AI model at all: the intents are recognised by their words. A local language model can be named
in the settings to recognise questions worded in other ways; it is then asked only which intent a question is and
which turbine or home it names, never for a figure. Only a model on this computer is used (an address on localhost);
nothing about the project leaves the computer.

    bohemian-wind ask FOLDER "Why is T07 producing less?"

[COMPLIANCE] Developer screening estimates, quoted from the project's own completed runs. Not for financing decisions.
"""
from __future__ import annotations

import json
import re
import urllib.parse
import urllib.request

from . import APP_NOTICE

INSUFFICIENT = "Evidence insufficient"
TURBINE = re.compile(r"\b(T\d{1,3})\b", re.I)
NUMBER_DBA = re.compile(r"(\d{2,3}(?:\.\d)?)\s*dB", re.I)

EXAMPLES = ("Why is T07 producing less?", "What if I remove T07?", "What if I remove every turbine above 40 dB(A) at the nearest home?",
            "What am I missing?", "Is my mast representative of the site?", "Which model did best against my second mast?",
            "How much energy does the layout give?", "Which homes are over the noise level?", "Which parcels should I prioritise?")


class AskError(ValueError):
    pass


def _run(project, step: str) -> tuple:
    """(result, its run name, why it is out of date or '')."""
    r = project.result(step)
    if not r:
        return None, "", ""
    return r, f"{step} run {r.get('at')}", project.stale_reason(step) or ""


def _fig(text: str, run: str, stale: str = "") -> dict:
    return {"text": text, "run": run, "out_of_date": stale}


def _answer(intent: str, text: str, figures=(), proposal=None, insufficient: bool = False, would_settle: str = "") -> dict:
    return {"intent": intent, "answer": text, "figures": list(figures), "proposal": proposal, "insufficient": insufficient,
            "would_settle": would_settle, "notice": APP_NOTICE}


# ---------- the intents ----------

def turbine_low(project, q: str, ids=None) -> dict:
    lay, run, stale = _run(project, "layout")
    if not lay:
        return _answer("turbine_low", f"{INSUFFICIENT}: there is no layout yet.", insufficient=True, would_settle="A run of Layout and energy.")
    pos = lay["positions"]
    want = (ids or [m.upper() for m in TURBINE.findall(q)])
    t = next((p for p in pos if p["id"].upper() in want), None) if want else min(pos, key=lambda p: p["p50_mwh"])
    if t is None:
        return _answer("turbine_low", f"This layout has no turbine {', '.join(want)}: it has {', '.join(p['id'] for p in pos)}.")
    n = len(pos)
    mean_p50 = sum(p["p50_mwh"] for p in pos) / n
    mean_ws = sum(p["free_ws"] for p in pos) / n
    mean_wake = sum(p["wake_loss_pct"] for p in pos) / n
    rank = sorted(pos, key=lambda p: p["p50_mwh"]).index(t) + 1
    figs = [_fig(f"{t['id']}: {t['p50_mwh']:,.0f} MWh a year net; the layout's turbines average {mean_p50:,.0f}", run, stale),
            _fig(f"{t['id']}: free wind {t['free_ws']:.2f} m/s at hub height; the layout's average {mean_ws:.2f} m/s", run, stale),
            _fig(f"{t['id']}: wake loss {t['wake_loss_pct']:.1f} %; the layout's average {mean_wake:.1f} %", run, stale)]
    reasons = []
    if t["free_ws"] < mean_ws - 0.05:
        reasons.append(f"it stands where the wind map gives less wind ({t['free_ws']:.2f} against {mean_ws:.2f} m/s)")
    if t["wake_loss_pct"] > mean_wake + 0.2:
        reasons.append(f"it stands more in other turbines' wakes ({t['wake_loss_pct']:.1f} against {mean_wake:.1f} %)")
    lead = (f"{t['id']} is number {rank} of {n} by energy. " + ("It yields less because " + " and ".join(reasons) + "."
            if reasons else "It is close to the layout's average in both wind and wake loss."))
    if stale:
        lead += f" The layout run is out of date ({stale}): these figures are from before the change."
    return _answer("turbine_low", lead + " Both come from the wind map and the wake model of the completed run, not from a measurement at the turbine.", figs)


def remove(project, q: str, ids=None) -> dict:
    lay, run, stale = _run(project, "layout")
    if not lay or project.status("layout") != "done":
        return _answer("remove", f"{INSUFFICIENT}: a scenario is made from an up-to-date layout, and there is none.", insufficient=True,
                       would_settle="A completed run of Layout and energy.")
    pos = {p["id"].upper(): p["id"] for p in lay["positions"]}
    m = NUMBER_DBA.search(q)
    if m and ("nearest home" in q.lower() or "above" in q.lower() or "over" in q.lower()):
        env, erun, estale = _run(project, "environment")
        if not env or estale:
            return _answer("remove", f"{INSUFFICIENT}: the noise screening is {'out of date' if env else 'not run'}, so the homes above "
                           f"{m.group(1)} dB(A) are not known.", insufficient=True, would_settle="A completed run of Noise and shadow flicker.")
        level = float(m.group(1))
        homes = [h for h in env["noise"]["receptors"] if h["level_dba"] > level]
        if not homes:
            return _answer("remove", f"No home is above {level:g} dB(A) in the screening, so no turbine would go.",
                           [_fig(f"Highest level at a home: {env['noise'].get('highest_dba', 0):.1f} dB(A)", erun)])
        near = sorted({h["nearest_turbine"] for h in homes})
        figs = [_fig(f"{len(homes)} homes above {level:g} dB(A); their nearest turbines: {', '.join(near)}", erun)]
        prop = {"action": "keep_and_remove", "remove": near, "new": f"Below {level:g} dB(A)",
                "says": f"A new scenario without {', '.join(near)}, made from the layout in use, which stays as it is. Nothing runs until you approve."}
        return _answer("remove", f"Taking out the turbine nearest to each home above {level:g} dB(A) would remove {', '.join(near)}. "
                       "That is the nearest turbine, not necessarily the loudest at each home: run the scenario to see the new levels.", figs, prop)
    want = [pos[i.upper()] for i in (ids or TURBINE.findall(q)) if i.upper() in pos]
    if not want:
        return _answer("remove", "Name the turbines to take out, for example T07.")
    tot = sum(p["p50_mwh"] for p in lay["positions"] if p["id"] in want)
    figs = [_fig(f"{', '.join(want)} yield{'s' if len(want) == 1 else ''} {tot:,.0f} MWh a year in the completed run", run)]
    prop = {"action": "keep_and_remove", "remove": want, "new": f"Without {' '.join(want)}",
            "says": f"A new scenario without {', '.join(want)}, made from the layout in use, which stays as it is. Nothing runs until you approve."}
    return _answer("remove", f"I can make a scenario without {', '.join(want)}. The farm loses at least what "
                   f"{'it yields' if len(want) == 1 else 'they yield'}, less any wake the others no longer lose; the preview gives a "
                   "preliminary figure at once and the full run the result.", figs, prop)


def missing(project, q: str, ids=None) -> dict:
    from . import review  # noqa: PLC0415
    o = review.overview(project)
    n = o["next"]
    figs = [_fig(g, "decision record lines") for g in o["gaps"]] + [_fig(f"{k} out of date: {w}", f"{k} run") for k, w in o["stale"].items()]
    text = (f"Next: {n['what']}. Why: {n['why']} What would change it: {n['would_change_it']}" if n else "Nothing is open on the decision record.")
    if o["also"]:
        text += " Also open: " + "; ".join(x["what"] for x in o["also"]) + "."
    return _answer("missing", text + " (From the overview's fixed rules, not a guess.)", figs)


def model_best(project, q: str, ids=None) -> dict:
    from . import models  # noqa: PLC0415
    used = [models.get("flow", project.s["map"]["engine"])]
    lay = project.result("layout")
    if lay and lay.get("wake_model") in models.keys("wake"):
        used.append(models.get("wake", lay["wake_model"]))
    figs = [_fig(f"{m.name}: {m.label}", "model catalogue") for m in used]
    return _answer("model_best", f"{INSUFFICIENT}: no measurement withheld from the models is on record for this project (a second mast "
                   "neither model was tied to). Without one, no model can be said to have done best here, and agreement between "
                   "models is not accuracy.", figs, insufficient=True,
                   would_settle="A second mast or LiDAR that the maps are not tied to, then the model comparison against it.")


def representative(project, q: str, ids=None) -> dict:
    mp, mrun, mstale = _run(project, "map")
    lay, lrun, _ = _run(project, "layout")
    figs = []
    if mp:
        figs.append(_fig(f"Wind map: {mp.get('min_ws', 0):.1f} to {mp.get('max_ws', 0):.1f} m/s at {mp.get('height_m', 0):g} m across the area", mrun, mstale))
    if lay:
        far = max(p.get("dist_mast_km") or 0 for p in lay["positions"])
        figs.append(_fig(f"Farthest turbine from the mast: {far:.1f} km", lrun))
    return _answer("representative", f"{INSUFFICIENT}: one mast cannot show how well it stands for ground it does not measure; the "
                   "wind map's spread says how much the model thinks the wind varies, not whether it is right there.", figs,
                   insufficient=True, would_settle="A second measurement on the ground in question, compared with what the map gave there before.")


def energy(project, q: str, ids=None) -> dict:
    lay, run, stale = _run(project, "layout")
    if not lay:
        return _answer("energy", f"{INSUFFICIENT}: there is no layout yet.", insufficient=True, would_settle="A run of Layout and energy.")
    figs = [_fig(f"{lay['n_placed']} turbines, {lay['capacity_mw']:.1f} MW", run, stale)]
    if lay.get("uncertainty"):
        u = lay["uncertainty"]
        figs += [_fig(f"Net energy P50 {lay['p50_gwh']:.1f} GWh a year after {lay['wake_loss_pct']:.1f} % wake loss and {lay['other_loss_pct']:.1f} % other losses", run, stale),
                 _fig(f"No P75 and no P90: {u['instead']}. {u['why']}" if u.get("withheld")
                      else f"P90 over 10 years {u['p90_10_year']:.1f} GWh a year", run, stale)]
    else:
        g = lay["range"]
        figs.append(_fig(f"About {lay['p50_gwh']:.0f} GWh a year, range {g['low_gwh']:.0f} to {g['high_gwh']:.0f} (no wind measured)", run, stale))
    return _answer("energy", "From the completed layout run" + (f", which is out of date ({stale})" if stale else "") + ".", figs)


def noise(project, q: str, ids=None) -> dict:
    env, run, stale = _run(project, "environment")
    if not env:
        return _answer("noise", f"{INSUFFICIENT}: the noise screening has not been run.", insufficient=True, would_settle="A run of Noise and shadow flicker.")
    nz = env["noise"]
    over = [h for h in nz["receptors"] if h.get("over_limit")]
    figs = [_fig(f"{nz['over_limit']:,} of {nz['n_receptors']:,} homes over {nz['limit_dba']:g} dB(A)", run, stale)]
    figs += [_fig(f"{h['name']}: {h['level_dba']:.1f} dB(A), nearest turbine {h['nearest_turbine']} at {h['distance_m']:.0f} m", run, stale) for h in over[:12]]
    return _answer("noise", ("No mapped home is over the level used." if not over else f"{len(over)} mapped homes are over the level used.")
                   + " Only mapped homes are screened: none mapped is not none there.", figs)


def parcels(project, q: str, ids=None) -> dict:
    return _answer("parcels", f"{INSUFFICIENT}: this project holds no parcels with their land rights, so there is nothing to rank "
                   "them by.", insufficient=True,
                   would_settle="A parcel file with a land-rights field, then 'Layouts and land side by side' (Decide), which shows the "
                                "turbines on each parcel and their energy.")


INTENTS = (
    ("remove", ("what if i remove", "remove ", "without t", "take out", "drop t")),
    ("turbine_low", ("producing less", "produce less", "lowest", "worst turbine", "why is t", "least energy", "underperform")),
    ("model_best", ("did best", "best model", "which model", "most accurate", "validated")),
    ("representative", ("representative", "stand for", "mast cover")),
    ("missing", ("missing", "what next", "next step", "gap", "what should i do", "investigate")),
    ("parcels", ("parcel", "land first", "prioritise", "prioritize")),
    ("noise", ("noise", "db(a)", "homes over", "home over", "which homes")),
    ("energy", ("energy", "p50", "p90", "gwh", "capacity", "how much")),
)
HANDLERS = {"turbine_low": turbine_low, "remove": remove, "missing": missing, "model_best": model_best,
            "representative": representative, "energy": energy, "noise": noise, "parcels": parcels}


def intent_of(q: str) -> str | None:
    low = " " + q.lower() + " "
    for key, words in INTENTS:
        if any(w in low for w in words):
            return key
    return None


def _local_model(question: str, url: str, model: str) -> tuple:
    """Ask a model on this computer (an OpenAI-style address on localhost) which intent the question is and which
    turbines it names. Returns (intent or None, [turbine ids]). Nothing but the question and the intent names is sent."""
    host = urllib.parse.urlsplit(url).hostname or ""
    if host not in ("localhost", "127.0.0.1", "::1"):
        raise AskError("Only a model on this computer is used (an address on localhost): nothing about the project leaves it.")
    prompt = ("Classify the question into exactly one of these intents: " + ", ".join(HANDLERS) +
              ". Reply with JSON only: {\"intent\": \"...\", \"turbines\": [\"T07\"]}. Question: " + question)
    body = json.dumps({"model": model, "messages": [{"role": "user", "content": prompt}], "temperature": 0}).encode()
    req = urllib.request.Request(url.rstrip("/") + "/chat/completions", data=body, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as r:          # noqa: S310 (localhost only, checked above)
        text = json.loads(r.read())["choices"][0]["message"]["content"]
    m = re.search(r"\{.*\}", text, re.S)
    got = json.loads(m.group(0)) if m else {}
    k = got.get("intent")
    return (k if k in HANDLERS else None), [str(t).upper() for t in got.get("turbines") or [] if TURBINE.fullmatch(str(t))]


def ask(project, question: str, model: dict | None = None) -> dict:
    """The answer to one question about the project: {"intent", "answer", "figures": [{"text", "run"}], "proposal",
    "insufficient", "would_settle", "how"}. model: {"url", "name"} of a local model, optional."""
    q = str(question or "").strip()
    if not q:
        raise AskError("Ask a question about this project.")
    key, ids, how = intent_of(q), None, "Question recognised by its words; no language model was used"
    if key is None and model and model.get("url"):
        key, ids = _local_model(q, model["url"], model.get("name") or "")
        how = f"Question recognised by the local model {model.get('name') or ''}: it chose the kind of question only; every figure is the program's"
    if key is None:
        out = _answer("none", "I answer from this project's completed runs, and did not recognise that question. Try: " + "; ".join(EXAMPLES) + ".")
    else:
        out = HANDLERS[key](project, q, ids)
    out["how"] = how
    out["question"] = q
    return out


def main(argv, say=print) -> int:
    from .project import Project, ProjectError  # noqa: PLC0415
    if len(argv) < 2:
        say('Usage: bohemian-wind ask FOLDER "question"')
        return 2
    try:
        r = ask(Project.open(argv[0]), " ".join(argv[1:]))
    except (AskError, ProjectError) as e:
        say(f"ERROR: {e}")
        return 2
    say(r["answer"])
    for f in r["figures"]:
        say(f"  {f['text']}  [{f['run']}{'; OUT OF DATE: ' + f['out_of_date'] if f['out_of_date'] else ''}]")
    if r["would_settle"]:
        say(f"What would settle it: {r['would_settle']}")
    if r["proposal"]:
        say(f"Proposal (not run): {r['proposal']['says']} To make it: bohemian-wind layout new FOLDER BASE NAME "
            + " ".join(f"--remove {t}" for t in r["proposal"]["remove"]))
    say(APP_NOTICE)
    return 0
