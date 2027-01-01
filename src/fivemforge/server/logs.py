"""Server console text: one shape for both editions, problems pulled out, each explained by the error table.

Legacy    `[    script:shop] text`, errors are recognised by their wording
Enhanced  `[17:30:14] [error] [citizen-server-i] text`
"""
from __future__ import annotations

import re

from .. import errors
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
    r"|was blocked from starting|can't run:|denied|unable to (connect|establish)|econnrefused|pool full, size|you lack the required entitlement|(?-i:\bER_[A-Z_]+)",
    re.I,
)
WARNING = re.compile(r"warning|hitch|deprecated|outdated|no longer|is a category, but has", re.I)
_STARTED_RES_RX = re.compile(r"^Started resource\s+(\S+)", re.I)
_NO_START_RX = re.compile(r"^Couldn't start resource\s+(\S+?)[.:]?(?:\s|$)", re.I)  # names such as PolyZone-2.6.1 hold dots
_ENTITLE_RX = re.compile(r"you lack the required entitlement to use\s+(\S+?)[.:]?(?:\s|$)", re.I)
_SCRIPT_ERR_RX = re.compile(r"script error|error loading script|error parsing script|syntax error", re.I)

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
    if re.match(r"^warning:\s*", text, re.I):
        level = "warning"
    else:
        level = "error" if ERROR.search(text) else "warning" if WARNING.search(text) else "info"
    if level == "error" and re.search(r"(^|\s)0 errors?\b|no errors?\b", text, re.I):
        level = "info"
    return {"level": level, "source": source, "text": re.sub(r"^((fatal )?error|warning): ", "", text, flags=re.I)}


def explain(text: str) -> dict:
    """{means, fix, guide} from the error table, or {}."""
    _, row, m = next(iter(errors.fitting(text)), (0, {}, None))
    return {k: errors.named(row, row[k], m) for k in ("means", "fix", "guide") if row.get(k)}


class _Reading:
    """The problems of a console text, line after line."""

    def __init__(self) -> None:
        self.rows: dict[tuple, dict] = {}
        self.last: dict | None = None                       # the problem the next lines may belong to
        self.started = self.script_errors = 0
        self.not_started: dict[str, dict] = {}
        self.reasons: dict[str, tuple[str, dict]] = {}      # said before "Couldn't start resource", by resource

    def line(self, raw: str) -> None:
        p = parse(raw)
        text = p["text"]
        if not text.strip():
            return
        if self.last and p["level"] == "info" and re.match(r"\s*(>|at |stack traceback|\^|- )", text):
            if self.last["count"] == 1 and len(self.last.setdefault("stack", [])) < 6:
                self.last["stack"].append(short(text, 200))
            return
        self.last = None
        if m := _STARTED_RES_RX.match(text):
            self.up(m[1].strip(".'\"").lower())
        elif m := _ENTITLE_RX.search(text):
            self.reasons[m[1].strip(".'\"").lower()] = (text, explain(text))
        elif m := _NO_START_RX.match(text):
            self.down(m[1].strip(".'\""), p)
        elif p["level"] != "info":
            self.other(p)

    def up(self, name: str) -> None:
        self.started += 1
        self.reasons.pop(name, None)
        if self.not_started.pop(name, None):  # a second attempt worked
            self.rows[("error", "no_start", name)]["started_later"] = True

    def down(self, name: str, p: dict) -> None:
        text, low = p["text"], name.lower()
        said, known = self.reasons.pop(low, ("", {}))
        known = known or explain(text)
        self.not_started.setdefault(low, {"resource": name, "reason": short(said, 120) if said else known.get("means") or "failed to start"})
        self.add(("error", "no_start", low), 0, {**p, "text": f"Couldn't start resource {name}: {said}" if said else text}, known)

    def other(self, p: dict) -> None:
        text, script = p["text"], p["level"] == "error" and bool(_SCRIPT_ERR_RX.search(p["text"]))
        self.script_errors += script
        self.add((p["level"], re.sub(r"\d+", "#", text)), 1 if script else 2 if p["level"] == "error" else 3, p)

    def add(self, key: tuple, rank: int, p: dict, known: dict | None = None) -> None:
        if key in self.rows:
            self.rows[key]["count"] += 1
        else:
            self.rows[key] = {"level": p["level"], "text": short(p["text"], 400), **({"source": p["source"]} if p["source"] else {}), "count": 1, "_rank": rank,
                              **(explain(p["text"]) if known is None else known)}
        self.last = self.rows[key]

    def end(self) -> None:
        """What was said about a resource and never followed by "Couldn't start resource"."""
        for low, (text, known) in self.reasons.items():
            self.rows[("error", "entitlement", low)] = {"level": "error", "text": short(text, 400), "count": 1, "_rank": 0, **known}
            self.not_started.setdefault(low, {"resource": low, "reason": short(text, 120)})


def whose(row: dict) -> str:
    """The resource a problem belongs to: the one whose code failed, else the one that printed it."""
    m = re.search(r"@([\w.\-]+)/", row["text"]) or re.match(r"(?:c-)?scripts?:([\w.\-]+)", row.get("source", "")) or _NO_START_RX.match(row["text"])
    return m[1].strip(".'\"") if m else ""


def problems(lines: list[str], limit: int = 20) -> dict:
    """{verdict, errors, warnings, by_resource?, items: [{level, text, source, count, stack?, means?, fix?}]}, repeated lines once with a count."""
    r = _Reading()
    for raw in lines:
        r.line(raw)
    r.end()
    items = [{k: v for k, v in x.items() if k != "_rank"} for x in sorted(r.rows.values(), key=lambda x: x["_rank"])]
    down = list(r.not_started.values())
    out = {
        "verdict": {"started": r.started, "not_started": down[:20], **({"not_started_total": len(down)} if len(down) > 20 else {}), "script_errors": r.script_errors},
        "errors": sum(x["level"] == "error" for x in items),
        "warnings": sum(x["level"] == "warning" for x in items),
    }
    counted: dict[str, int] = {}
    for x in items:
        if x["level"] == "error" and not x.get("started_later") and (name := whose(x)):
            counted[name] = counted.get(name, 0) + x["count"]
    if len(counted) > 1:      # with one there is nothing to choose
        out["by_resource"] = dict(sorted(counted.items(), key=lambda kv: -kv[1])[:12])
    out["items"] = items[:limit]
    if len(items) > limit:
        out["not_shown"] = len(items) - limit
    return out
