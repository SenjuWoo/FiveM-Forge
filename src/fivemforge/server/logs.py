"""Server console text: one shape for both editions, problems pulled out, each explained by the error table.

Legacy    `[    script:shop] text`, errors are recognised by their wording
Enhanced  `[17:30:14] [error] [citizen-server-i] text`
"""
from __future__ import annotations

import re

from .. import guides
from ..util import short
from .cfg import mask

LEGACY = re.compile(r"^\[ *([\w:+./ -]{1,60}?) *\] (.*)$")
CLIENT = re.compile(r"^\[ *\d+\] \[[^\]]*\] +[^/]*/ (.*)$")  # logs/CitizenFX_log_*.log: [ms] [process] thread/ text
ENHANCED = re.compile(r"^(?:cfx> )?\[(\d\d:\d\d:\d\d)\] \[ *(\w+)\] \[ *([\w:+./ -]+?) *\] (.*)$")

# Wording of problems on Legacy, which prints no level.
ERROR = re.compile(
    r"(^|\s)(fatal error:|script error in|error loading script|error parsing script|syntax error|error:|error while |exception)"
    r"|failed to (load|start|verify|parse)|could not (find|open|bind|parse|start|authenticate|load)|couldn't (find|start|stop|load)"
    r"|does not have a resource manifest|exists in more than one place|unknown file in resource|no such (config file|command|export)"
    r"|was blocked from starting|can't run:|denied|unable to (connect|establish)|econnrefused|er_[a-z_]+",
    re.I,
)
WARNING = re.compile(r"warning|hitch|deprecated|outdated|no longer|is a category, but has", re.I)

FATAL = re.compile(
    r"fatal error:|a valid license check is required|could not authenticate server license key|"
    r"sv_licensekey specified\.|failed to authenticate",
    re.I,
)


def strip(text: str) -> str:
    """No terminal colours, no ^1 colour codes, no secrets."""
    text = re.sub(r"\x1b\[[0-9;?]*[A-Za-z]", "", text)
    return mask(re.sub(r"\^[0-9*_~=r]", "", text)).rstrip()


def parse(line: str) -> dict:
    """{level: error|warning|info, source, text}"""
    line = strip(line)
    m = CLIENT.match(line)
    if m:
        line = m[1]
    m = ENHANCED.match(line)
    if m:
        level = {"error": "error", "critical": "error", "warn": "warning", "warning": "warning"}.get(m[2].lower(), "info")
        text = m[4]
        source = m[3]
        if level == "info" and re.search(r"SCRIPT ERROR", text):
            level = "error"
        return {"level": level, "source": source, "text": text}
    m = LEGACY.match(line)
    source, text = (m[1], m[2]) if m else ("", line)
    level = "error" if ERROR.search(text) else "warning" if WARNING.search(text) else "info"
    if level == "error" and re.search(r"(^|\s)0 errors?\b|no errors?\b", text, re.I):
        level = "info"
    return {"level": level, "source": source, "text": re.sub(r"^((fatal )?error|warning): ", "", text, flags=re.I)}


def explain(text: str) -> dict:
    """{means, fix, guide} from the error table, or {}."""
    row = next((r for r in guides.errors() if r["rx"].search(text)), None)
    return {k: row[k] for k in ("means", "fix", "guide") if row.get(k)} if row else {}


def problems(lines: list[str], limit: int = 20) -> dict:
    """{errors, warnings, items: [{level, text, source, count, stack?, means?, fix?}]}, repeated lines once with a count."""
    rows: dict[tuple, dict] = {}
    last = None
    for raw in lines:
        p = parse(raw)
        if not p["text"].strip():
            continue
        if last and p["level"] == "info" and re.match(r"\s*(>|at |stack traceback|\^|- )", p["text"]):
            if last["count"] == 1 and len(last.setdefault("stack", [])) < 6:
                last["stack"].append(short(p["text"], 200))
            continue
        last = None
        if p["level"] == "info":
            continue
        key = (p["level"], re.sub(r"\d+", "#", p["text"]))
        if key in rows:
            rows[key]["count"] += 1
            last = rows[key]
            continue
        last = rows[key] = {
            "level": p["level"],
            "text": short(p["text"], 400),
            **({"source": p["source"]} if p["source"] else {}),
            "count": 1,
            **explain(p["text"]),
        }
    items = sorted(rows.values(), key=lambda r: r["level"] != "error")
    out = {"errors": sum(r["level"] == "error" for r in items), "warnings": sum(r["level"] == "warning" for r in items), "items": items[:limit]}
    if len(items) > limit:
        out["not_shown"] = len(items) - limit
    return out
