"""The two texts that belong to a crash of the game: the .gamelog the game writes beside a dump, and the client log of that time."""
from __future__ import annotations

import calendar
import re
import time
from pathlib import Path

from ..server import logs
from ..util import read_text, short

FULL = 0.97         # the game itself fills some tables to 96 %
BEGIN = re.compile(r"^\[ *(\d+)\].*--- BEGIN LOGGING AT (.+?) ---")
STAMP = re.compile(r"^\[ *(\d+)\] \[ *([^\]]*?)\]")
NEAR = 30           # seconds before a crash that count


def gamelog(path: Path) -> dict:
    """Where the player was, what was loaded, and which tables of the game were nearly full."""
    text = read_text(path)
    out: dict = {}
    if m := re.search(r"Player Position \((-?[\d.]+);(-?[\d.]+);(-?[\d.]+)\)", text):
        out["position"] = [round(float(x), 1) for x in m.groups()]
    for key, rx in (("game", r"Version : (\S+)"), ("vehicle", r"Current Vehicle : (.+)"), ("state", r"Game State : (.+)")):
        if (m := re.search(rx, text)) and m[1].strip() not in ("None", "Game Running"):
            out[key] = m[1].strip()
    if re.search(r"Is Out of memory\s*:\s*Yes", text):
        out["out_of_memory"] = True
    if (m := re.search(r"Physical Free\s*:\s*\(\s*(\d+)Mb", text)) and int(m[1]) < 1000:
        out["free_memory_of_the_pc_mb"] = int(m[1])
    rows = _tables(text)
    if near := [f"{name}: {used} of {size}" for name, size, used in rows if used >= size * FULL]:
        out["nearly_full"] = near[:12]
    out["full"] = [name for name, size, used in rows if used >= size]
    return {k: v for k, v in out.items() if v not in ([], None, "")}


def _tables(text: str) -> list[tuple[str, int, int]]:
    """Pools as `Name, address, storage, size, used`, stores as `Name, size, used`; the game sometimes leaves out the line break."""
    out = {}
    for m in re.finditer(r"([A-Za-z]\w{3,}), [0-9A-F]{16}, \d+, (\d+), (\d+)", text):
        out[m[1]] = (m[1], int(m[2]), int(m[3]))
    stores = text.partition("ASSET STORES INFO")[2].partition("======\n")[2].partition("====")[0].partition("Used")[2]
    for m in re.finditer(r"([A-Za-z]\w*?), (\d+), (\d+)(?=[A-Za-z\s]|$)", stores):
        out[m[1]] = (m[1], int(m[2]), int(m[3]))
    return [r for r in out.values() if r[1] > 1]


def client_log(folder: Path, when: float) -> Path | None:
    """The log that was written when the game crashed: the last one begun before that."""
    best = None
    for p in Path(folder).glob("CitizenFX_log_*.log"):
        began = _began(p, p.stat().st_mtime)
        if began and began <= when + 5 and p.stat().st_mtime >= when - 120 and (not best or began > best[0]):
            best = (began, p)
    return best[1] if best else None


def _began(path: Path, ended: float | None) -> float | None:
    """When its clock stood at 0. The client writes that hour in UTC, older ones in the time of the PC: the one that fits its end counts."""
    with open(path, encoding="utf-8", errors="replace") as f:
        for _, line in zip(range(20), f):
            if m := BEGIN.match(line):
                try:
                    said = time.strptime(m[2], "%a %b %d %H:%M:%S %Y")
                    ways = [read(said) - int(m[1]) / 1000 for read in (calendar.timegm, time.mktime)]
                    ran = _last_stamp(path)
                    return min(ways, key=lambda began: abs(began + ran - ended)) if ended else ways[0]
                except (ValueError, OverflowError):
                    return None
    return None


def _last_stamp(path: Path) -> float:
    with open(path, "rb") as f:
        f.seek(max(0, path.stat().st_size - 60_000))
        rows = f.read().decode("utf-8", "replace").splitlines()
    return next((int(m[1]) / 1000 for x in reversed(rows) if (m := STAMP.match(x))), 0.0)


def last_lines(path: Path, when: float | None) -> list[str]:
    """The lines of the 30 seconds before the crash, or before the end of the log."""
    with open(path, "rb") as f:
        f.seek(max(0, path.stat().st_size - 3_000_000))
        lines = f.read().decode("utf-8", "replace").splitlines()
    began = _began(path, when)
    stamps = [int(m[1]) / 1000 if (m := STAMP.match(x)) else None for x in lines]
    known = [s for s in stamps if s is not None]
    if not known:
        return lines[-200:]
    end = min(when - began + 1, known[-1]) if when and began else known[-1]
    out, now = [], 0.0
    for text, stamp in zip(lines, stamps):
        now = stamp if stamp is not None else now
        if end - NEAR <= now <= end:
            out.append(text)
    return out


def said(lines: list[str]) -> dict:
    """What of it can have to do with a crash, the likeliest first; else the last lines as they are."""
    rows = [r for r in logs.problems(lines, 100)["items"] if not str(r.get("means", "")).startswith("normal")]
    rows.sort(key=_weight)
    out: dict = {"problems": [{**{k: r[k] for k in ("count", "means", "fix", "guide") if r.get(k)}, "text": short(r["text"], 240)} for r in rows[:5]]} if rows else {}
    if not rows or _weight(rows[0]) > 1:
        out["last_lines"] = [short(logs.strip(re.sub(r"^\[ *\d+\] \[[^\]]*\] +[^/]*/ ", "", x)), 200) for x in lines[-6:]]
    return out


def _weight(row: dict) -> int:
    text = row["text"]
    if re.search(r"Pool Full|out of memory|stopped responding|fatal|game crash|failed to allocate", text, re.I):
        return 0
    if "SCRIPT ERROR" in text.upper() or row.get("means") and row["level"] == "error":
        return 1
    return 2 if row["level"] == "error" else 3
