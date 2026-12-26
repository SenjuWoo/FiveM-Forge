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
    r"|was blocked from starting|can't run:|denied|unable to (connect|establish)|econnrefused|you lack the required entitlement|(?-i:\bER_[A-Z_]+)",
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
    row = next((r for r in guides.errors() if r["rx"].search(text)), None)
    return {k: row[k] for k in ("means", "fix", "guide") if row.get(k)} if row else {}


def problems(lines: list[str], limit: int = 20) -> dict:
    """{verdict, errors, warnings, items: [{level, text, source, count, stack?, means?, fix?}]}, repeated lines once with a count."""
    rows: dict[tuple, dict] = {}
    last = None
    started_count = 0
    not_started: list[dict] = []
    not_started_seen: set[str] = set()
    script_errors = 0
    pending_reasons: dict[str, tuple[str, dict]] = {}
    for raw in lines:
        p = parse(raw)
        text = p["text"]
        if not text.strip():
            continue
        if last and p["level"] == "info" and re.match(r"\s*(>|at |stack traceback|\^|- )", text):
            if last["count"] == 1 and len(last.setdefault("stack", [])) < 6:
                last["stack"].append(short(text, 200))
            continue
        last = None
        up = _STARTED_RES_RX.match(text)
        if up:
            started_count += 1
            low = up[1].strip(".'\"").lower()
            pending_reasons.pop(low, None)
            if low in not_started_seen:  # a second attempt worked
                not_started_seen.discard(low)
                not_started[:] = [r for r in not_started if r["resource"].lower() != low]
                rows[("error", "no_start", low)]["started_later"] = True
            continue
        em = _ENTITLE_RX.search(text)
        if em:
            rname = em.group(1).strip(".'\"")
            pending_reasons[rname.lower()] = (text, explain(text))
            continue
        nsm = _NO_START_RX.match(text)
        if nsm:
            rname = nsm.group(1).strip(".'\"")
            rlow = rname.lower()
            reason_info = pending_reasons.pop(rlow, None)
            if reason_info:
                rtext, rexplain = reason_info
                combined = f"Couldn't start resource {rname}: {rtext}"
                exp = rexplain or explain(text)
                short_reason = short(rtext, 120)
            else:
                combined = text
                exp = explain(text)
                short_reason = exp.get("means") or "failed to start"
            if rlow not in not_started_seen:
                not_started_seen.add(rlow)
                not_started.append({"resource": rname, "reason": short_reason})
            key = ("error", "no_start", rlow)
            if key in rows:
                rows[key]["count"] += 1
                last = rows[key]
            else:
                last = rows[key] = {
                    "level": "error",
                    "text": short(combined, 400),
                    **({"source": p["source"]} if p["source"] else {}),
                    "count": 1,
                    "_rank": 0,
                    **exp,
                }
            continue
        if p["level"] == "info":
            continue
        if p["level"] == "error" and _SCRIPT_ERR_RX.search(text):
            script_errors += 1
            rank = 1
        elif p["level"] == "error":
            rank = 2
        else:
            rank = 3
        key = (p["level"], re.sub(r"\d+", "#", text))
        if key in rows:
            rows[key]["count"] += 1
            last = rows[key]
            continue
        last = rows[key] = {
            "level": p["level"],
            "text": short(text, 400),
            **({"source": p["source"]} if p["source"] else {}),
            "count": 1,
            "_rank": rank,
            **explain(text),
        }
    # Flush any unmatched entitlement error lines that were not followed by Couldn't start resource
    for rlow, (rtext, rexplain) in pending_reasons.items():
        key = ("error", "entitlement", rlow)
        rows[key] = {
            "level": "error",
            "text": short(rtext, 400),
            "count": 1,
            "_rank": 0,
            **rexplain,
        }
        if rlow not in not_started_seen:
            not_started_seen.add(rlow)
            not_started.append({"resource": rlow, "reason": short(rtext, 120)})
    items = sorted(rows.values(), key=lambda r: r.get("_rank", 3))
    clean_items = [{k: v for k, v in r.items() if k != "_rank"} for r in items]
    verdict = {
        "started": started_count,
        "not_started": not_started[:20],
        **({"not_started_total": len(not_started)} if len(not_started) > 20 else {}),
        "script_errors": script_errors,
    }
    out = {
        "verdict": verdict,
        "errors": sum(r["level"] == "error" for r in clean_items),
        "warnings": sum(r["level"] == "warning" for r in clean_items),
        "items": clean_items[:limit],
    }
    if len(clean_items) > limit:
        out["not_shown"] = len(clean_items) - limit
    return out
