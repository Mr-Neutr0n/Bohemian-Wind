"""Report details: who a report is from.

A result belongs to the user who made it, so a report carries the user's name and never the name of the company that
makes the program. The details are a name, an organisation, a logo, a prefix for document numbers and a line for the
foot of the page: all optional, kept in the project and remembered on this computer for the next one
(~/.bohemian-wind/report_details.json), and never sent anywhere. No calculation reads them, so nothing goes out of
date when they change. With no name a report says "Preparer not named" and is written all the same.
"""
from __future__ import annotations

import io
import json
from pathlib import Path

FIELDS = ("name", "organisation", "prefix", "footer")          # and "logo", a picture kept beside the project
LIMITS = {"name": 120, "organisation": 160, "prefix": 20, "footer": 300}
LABELS = {"name": "Name", "organisation": "Organisation", "prefix": "Prefix for document numbers", "footer": "Line at the foot of the page"}
NOT_NAMED = "Preparer not named"
LOGO = ("report_details", "logo.png")                          # in the project's folder
MAX_LOGO_BYTES, MAX_LOGO_PX = 10_000_000, 1600


class IssuerError(ValueError):
    """Report details that cannot be kept; the message says why."""


def home() -> Path:
    return Path.home() / ".bohemian-wind"


def _clean(values: dict) -> dict:
    out = {}
    for k in FIELDS:
        v = " ".join(str(values.get(k) or "").split())          # one line, no stray spaces
        if len(v) > LIMITS[k]:
            raise IssuerError(f"{LABELS[k]} is too long: {len(v)} characters, and there is room for {LIMITS[k]}.")
        out[k] = v
    return out


def logo_png(path) -> bytes:
    """A logo file as a PNG no larger than a report needs."""
    from PIL import Image, UnidentifiedImageError  # noqa: PLC0415
    p = Path(str(path).strip().strip('"'))
    if not p.is_file():
        raise IssuerError(f"The logo was not found: {p}")
    if p.stat().st_size > MAX_LOGO_BYTES:
        raise IssuerError("The logo file is larger than 10 MB. Save a smaller picture and choose that.")
    try:
        with Image.open(p) as im:
            im.load()
            im = im.convert("RGBA")
            im.thumbnail((MAX_LOGO_PX, MAX_LOGO_PX))
            buf = io.BytesIO()
            im.save(buf, "PNG")
    except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError) as e:
        raise IssuerError(f"{p.name} is not a picture the reports can use: choose a PNG or a JPEG.") from e
    return buf.getvalue()


def remembered() -> dict:
    """The details last saved on this computer, or empty ones."""
    try:
        got = json.loads((home() / "report_details.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        got = {}
    out = {k: str((got if isinstance(got, dict) else {}).get(k) or "") for k in FIELDS}
    f = home() / "report_logo.png"
    out["logo"] = str(f) if f.is_file() else ""
    return out


def details(project=None) -> dict:
    """The details a report made now carries: the project's own, else the ones remembered on this computer. "logo" is
    the picture's path, or empty."""
    own = project.s.get("report_details") if project is not None else None
    if not isinstance(own, dict):
        return remembered()
    out = {k: str(own.get(k) or "") for k in FIELDS}
    f = project.folder.joinpath(*LOGO)
    out["logo"] = str(f) if f.is_file() else ""
    return out


def who(d: dict) -> str:
    """The preparer in words."""
    return ", ".join(x for x in (d.get("name"), d.get("organisation")) if x) or NOT_NAMED


def named(d: dict) -> bool:
    return bool(d.get("name") or d.get("organisation"))


def save(project, values: dict, remember: bool = True) -> dict:
    """Keep the details in the project and, unless told not to, on this computer for the next one. values: the fields,
    and "logo": a picture's path to take, "" to take the logo away, or None to leave it. A field left out keeps what
    it had."""
    now = details(project)
    clean = _clean({k: values[k] if k in values else now[k] for k in FIELDS})
    logo = values.get("logo")
    png = logo_png(logo) if logo else (b"" if logo == "" else (Path(now["logo"]).read_bytes() if now["logo"] else b""))
    targets = []
    if project is not None:
        targets.append(project.folder.joinpath(*LOGO))
    if remember or project is None:
        home().mkdir(parents=True, exist_ok=True)
        (home() / "report_details.json").write_text(json.dumps(clean, indent=1, ensure_ascii=False), encoding="utf-8")
        targets.append(home() / "report_logo.png")
    for f in targets:
        if png:
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_bytes(png)
        else:
            f.unlink(missing_ok=True)
    if project is not None:
        project.s["report_details"] = clean
        project.save()
    return details(project)


def line_html(d: dict) -> str:
    """The preparer's line on a web page report."""
    from html import escape  # noqa: PLC0415
    foot = f'<div class="small">{escape(d["footer"])}</div>' if d.get("footer") else ""
    return f'<div class="small prepared">Prepared by: {escape(who(d))}</div>{foot}'
