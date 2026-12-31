"""A log of a bad session beside one or several of good ones: what stands only in the bad one, and which warnings stand in both and are not the cause."""
from __future__ import annotations

import re
from collections import Counter
from pathlib import Path

from .. import errors
from ..util import ForgeError, read_text, short
from . import logs

# Lines every session has in another order or number
NOISE = re.compile(r"ResourceCache::|Saved cache|OnConnectionProgress|InitFunctions?:|Instrumented function|took \S*\d+ ?m?sec|^\s*$|LoadScreenFuncs|"
                   r"GUID|heap|thread hitch|garbage|Loaded texture|BEGIN LOGGING|streaming entry", re.I)
# Numbers that differ between two good sessions too
RESTLESS = re.compile(r"\b(m?s|msec|ms|seconds?|bytes|[KMG]i?B|port|ping|pid|handle)\b|0x|\d\d:\d\d", re.I)
SHOWN = 12


def _key(text: str) -> str:
    text = re.sub(r"\b(?:[0-9a-f]{12,}|0x[0-9a-f]+|[0-9A-F]{8})\b", "#", text, flags=re.I)
    return re.sub(r"\d+", "#", text).strip()


class _Log:
    def __init__(self, path: Path):
        self.name = path.name
        self.first: dict[str, tuple[int, str]] = {}     # what a line says without its numbers: where it stands first, and the line
        self.count: Counter = Counter()
        for n, raw in enumerate(read_text(path).splitlines(), 1):
            text = logs.parse(raw)["text"].strip()
            if not text or NOISE.search(text):
                continue
            key = _key(text)
            self.first.setdefault(key, (n, text))
            self.count[key] += 1


def compare(bad: Path, good: list[Path], full: bool = False) -> dict:
    for p in good:
        if not p.is_file():
            raise ForgeError(f"no such file: {p}", "--good takes logs of sessions in which it worked: CitizenFX_log_*.log in %LOCALAPPDATA%\\FiveM\\FiveM.app\\logs")
        if p.resolve() == bad.resolve():
            raise ForgeError("the good log and the bad one are the same file", "--good takes the log of a session in which it worked")
    now, before = _Log(bad), [_Log(p) for p in good]
    if not now.first or not all(x.first for x in before):
        raise ForgeError("one of the logs is empty", "take the logs of whole sessions")
    most = 10**6 if full else SHOWN
    known_before = set().union(*(x.first for x in before))
    fresh = [k for k in now.first if k not in known_before]
    suspects, plain = [], []
    for k in fresh:
        n, text = now.first[k]
        row = next(iter(errors.known([text])), None)
        if row and not str(row["means"]).startswith("normal"):
            suspects.append({**row, "line": n, "count": now.count[k]})
        else:
            plain.append((n, text))
    harmless = [r for k, (n, text) in now.first.items() if k in known_before for r in errors.known([text]) if not str(r["means"]).startswith("normal")]
    gone = [x.first for x in before][0]
    gone = {k: v for k, v in gone.items() if k not in now.first and all(k in x.first for x in before)}
    out: dict = {
        "ok": not suspects,
        "says": f"{len(suspects)} known problem{'' if len(suspects) == 1 else 's'} only in the bad log, {len(harmless)} in both",
        "only_in_the_bad_one": suspects[:most],
        "in_both_so_not_the_cause": list(dict.fromkeys(short(r["text"], 110) for r in harmless))[:6],
        "other_new_lines": _grouped(plain)[:most],
        "missing_now": _grouped(list(gone.values()))[:most],
        "other_numbers": _numbers(now, before)[:most],
    }
    out = {k: v for k, v in out.items() if v not in ([], None)}
    if len(good) == 1:
        out["tip"] = "a second good log takes most of the chance out: --good a.log --good b.log"
    out["then"] = ["change one thing only, close FiveM completely, start again: settings and files of the game count from the next start",
                   "gone? Put it back once: when the fault returns, that was the cause. Two things changed at once prove nothing"]
    out["next"] = f"fivemforge guide {suspects[0]['guide']}" if suspects and suspects[0].get("guide") else "fivemforge guide debugging it-worked-before"
    return out


def _grouped(rows: list[tuple[int, str]]) -> list[dict]:
    """Forty lines about the files of one pack are one line with a number."""
    out: dict[str, dict] = {}
    for n, text in rows:
        key = re.sub(r"(\b[\w-]+:/)\S+", r"\1...", _key(text))
        if key in out:
            out[key]["count"] = out[key].get("count", 1) + 1
        else:
            out[key] = {"line": n, "text": short(text, 170)}
    return list(out.values())


def _numbers(now: _Log, before: list[_Log]) -> list[dict]:
    """Lines that all logs have once, with a number that was the same in every good one and is another now."""
    out = []
    for k, (n, text) in now.first.items():
        if "#" not in k or now.count[k] > 1 or RESTLESS.search(text) or any(x.count.get(k) != 1 for x in before):
            continue
        was = {x.first[k][1] for x in before}
        if len(was) == 1 and text not in was:
            out.append({"line": n, "was": short(was.pop(), 120), "is": short(text, 120)})
    return out
