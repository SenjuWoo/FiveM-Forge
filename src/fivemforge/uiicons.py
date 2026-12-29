"""Line icons for pages: a table of names with their lines (Tabler Icons, MIT), and the file a page of the kit loads them from.

A page carries only the icons it uses: web/kit/icons.js is written from its names, so 300 bytes each and no font.
"""

from __future__ import annotations

import json
import re
from difflib import SequenceMatcher
from functools import cache
from pathlib import Path

from .util import PKG, ForgeError, read_text, write_text

FILE = "web/kit/icons.js"
HEAD = """// The icons of this page, one line each: `fivemforge ui icons <word>` finds more, `fivemforge ui icons add <name> --into <resource>` adds them.
// Tabler Icons (https://github.com/tabler/tabler-icons), MIT License, Copyright (c) 2020-2026 Paweł Kuna.
// @ts-check

/** @type {Record<string, string>} */
export const ICONS = {
"""
# What people type for what the set calls something else.
WORDS = {
    "money": "cash coin", "auto": "car", "coche": "car", "arma": "crosshair target", "waffe": "crosshair target", "gun": "crosshair target", "weapon": "crosshair target", "geld": "cash coin",
    "dinero": "cash coin", "haus": "home building", "casa": "home building", "house": "home building", "food": "meat bread burger apple", "essen": "meat bread", "drink": "bottle cup",
    "trinken": "bottle cup", "health": "heart heartbeat", "leben": "heart", "vida": "heart", "armour": "shield", "armor": "shield", "phone": "device-mobile phone", "handy": "device-mobile",
    "close": "x", "delete": "trash", "search": "search", "suche": "search", "gear": "settings", "gas": "gas-station", "fuel": "gas-station droplet", "benzin": "gas-station",
    "police": "shield-star badge", "polizei": "shield-star badge", "job": "briefcase", "arbeit": "briefcase", "inventory": "backpack box", "clothes": "shirt", "kleidung": "shirt", "ropa": "shirt",
    "music": "music player", "player": "user users", "person": "user", "time": "clock", "map": "map map-pin", "karte": "map", "fish": "fish", "drug": "leaf pill flask", "medic": "first-aid-kit ambulance",
}


@cache
def table() -> dict[str, list[str]]:
    return json.loads((PKG / "ui/icons.json").read_text(encoding="utf-8"))["icons"]


def _near(word: str) -> list[str]:
    names = table()
    like = {n: max(SequenceMatcher(None, word, part).ratio() for part in {n, *n.split("-")}) for n in names}
    return sorted(names, key=lambda n: -like[n])[:6]


def find(words: str, limit: int = 20) -> dict:
    names = table()
    wanted = [w for w in re.split(r"[\s,]+", words.lower()) if w]
    if not wanted:
        return {"ok": True, "icons": len(names), "names": " ".join(names), "next": "fivemforge ui icons <word>"}
    asked = {x for w in wanted for x in [w, *WORDS.get(w, "").split()]}
    scored = []
    for name, (_, tags) in names.items():
        parts, tagged = name.split("-"), tags.lower().split()
        score = sum(8 if name == w else 5 if w in parts else 3 if any(p.startswith(w) for p in parts) else 2 if w in tagged else 0 for w in asked)
        if score:
            scored.append((-score, len(name), name))
    hits = [n for *_, n in sorted(scored)][: max(limit, 1)]
    if not hits:
        raise ForgeError(f"no icon for {words!r}", f"closest names: {', '.join(_near(wanted[0]))}; `fivemforge ui icons` lists all {len(names)}", code=1)
    return {"ok": True, "icons": hits, "use": f'icon("{hits[0]}")', "next": f"fivemforge ui icons add {' '.join(hits[:2])} --into <resource>"}


def written(names: list[str], extra: dict[str, str] | None = None) -> str:
    rows = {n: table()[n][0] for n in names if n in table()} | (extra or {})
    return HEAD + "".join(f"  {json.dumps(n)}: {json.dumps(d)},\n" for n, d in sorted(rows.items())) + "};\n"


def used(files: dict[str, bytes]) -> str:
    """icons.js for a page that is being made: what its scripts name in quotes, and what Lua and JSON name on a line that speaks of icons."""
    names = set()
    for rel, data in files.items():
        if rel.endswith((".js", ".tsx", ".lua", ".json")) and "/built/" not in rel:
            for line in data.decode("utf-8", "replace").split("\n"):
                if rel.endswith((".js", ".tsx")) or "icon" in line.lower():
                    names |= {m[1] for m in re.finditer(r"""["']([a-z][\w-]*)["']""", line) if m[1] in table()}
    return written(sorted(names))


def held(path: Path) -> dict[str, str]:
    """The icons a page has already, its own drawings included."""
    return {m[1]: m[2] for m in re.finditer(r'^\s*"([\w-]+)":\s*"([^"]+)",?\s*$', read_text(path), re.M)} if path.is_file() else {}


def add(resource: Path, names: list[str]) -> dict:
    path = resource / FILE
    if not path.is_file():
        raise ForgeError(f"{resource.name} has no {FILE}", "only pages made with the kit take icons this way: fivemforge new page <name>", next="fivemforge new --list")
    unknown = [n for n in names if n not in table()]
    if unknown:
        raise ForgeError(f"no icon {unknown[0]!r}", f"closest names: {', '.join(_near(unknown[0]))}", next=f"fivemforge ui icons {unknown[0]}")
    have = held(path)
    write_text(path, written(names, have))
    return {"ok": True, "added": [n for n in names if n not in have], "file": str(path), "icons": len(set(have) | set(names)), "use": f'icon("{names[0]}")'}
