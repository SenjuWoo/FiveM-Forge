"""`check --policy`: which rules of the platform the files of a resource or a server touch, with the text of the rule, its date and its link.

Advice and never a verdict: it exits with 0 whatever it finds. The rules stand in knowledge/data/platform-rules.json, the words that are
looked for in knowledge/policy_words.json, how they are looked for in finders.py.
"""
from __future__ import annotations

import re
import time
from pathlib import Path

from .. import data, survey
from ..resources import Resource, locate
from ..server import cfg as config
from ..server import is_server, quote
from ..util import ForgeError, dumps, short
from . import finders

ORDER = ("cash-out", "currency", "chance", "escrow", "voices", "music", "brands", "name", "notice", "adverts", "crypto", "shop", "titles", "armed", "adult", "ai", "listing")
DO = {
    "chance": "sell the thing itself for a fixed price, or give the draw away for free as an event",
    "currency": "sell nothing that puts money of the game into an account: looks, a place in the queue or your own work are other things",
    "shop": "sell through the approved shop only (Tebex, or the Cfx Marketplace)",
    "crypto": "take real coins out; an invented one gets an invented name",
    "adverts": "take the promotion out of the server",
    "brands": "rename it, and change or blur badges and logos. Invented makers of the game such as Vapid or Ubermacht are fine",
    "titles": "take assets of other Rockstar games out",
    "armed": "use invented organisations",
    "adult": "look at it, and take pornography out",
    "ai": "ask Cfx.re before you build on it; there is no clear answer",
    "escrow": "get the original from its author, or take it off the server",
    "music": "keep only what you made or have a permission for, and write down where each track is from. `fivemforge audio make` draws own sounds",
    "voices": "take changed speech of the game out; new recordings are fine",
    "name": "choose a name without marks of Rockstar and without `official`",
    "notice": "put the notice and an e-mail address on the website, the shop and the loading screen",
    "listing": "set it in the Cfx Portal (portal.cfx.re)",
}
PATIENCE = 40                                   # seconds for the names inside texture files; a big clothing server has 50,000 of them
ASK = [
    "Does the shop sell money of the game, chances, or cars, clothes and weapons that Rockstar made? The files do not show what a package contains.",
    "Do website, shop and Discord carry the notice and an e-mail address?",
    "Is somebody shown or heard who really exists, and did that person agree in writing?",
    "Do you know for every song and every bought resource where it came from?",
]
NOTICE = re.compile(r"(?i)not\s+(?:\w+,?\s+){0,3}(?:approved|sponsored|endorsed|affiliated|associated)\b.{0,90}\b(?:rockstar|take-?two)", re.S)
MARKS = re.compile(r"(?i)\brockstar\b|grand\s+theft\s+auto|\bgta\b|\bred\s+dead\b|take-?two|\bofficial\b")
LISTED = ("sv_projectname", "sv_projectdesc", "sv_hostname")
PICTURES = {".png", ".jpg", ".jpeg", ".webp", ".ytd"}


def rules() -> dict[str, dict]:
    t = data.table("platform-rules")
    return {r[0]: dict(zip(t.columns, r)) for r in t.rows}


def _plain(text: str) -> str:
    return re.sub(r"\^\d", "", text).strip()


def _server(server: Path, texts: list[finders.Texts], rows: list, good: list[str]) -> None:
    """What only the whole server shows: its names in server.cfg, the list entry, the notice."""
    cfg = config.parse(server)
    name = ""
    for key in LISTED:
        line = cfg.get(key)
        if not line:
            continue
        value = _plain(line.convar[1])
        name = name or value
        m = MARKS.search(value)
        if m:
            rows.append(("name", "look" if m[0].lower() == "official" else "likely", "server.cfg", line.line, value[:90], f"`{m[0]}` stands in {line.convar[0]}"))
    tags = cfg.value("tags")
    if len([x for x in tags.split(",") if x.strip()]) > 5:
        rows.append(("listing", "likely", "server.cfg", cfg.get("tags").line, tags[:90], "more than five tags; the list shows the first five"))
    where = next((f"{t.res.name}/{f}" for t in texts for f, text in t.files.items() if Path(f).suffix.lower() in finders.MARKUP | finders.PROSE | finders.CODE and NOTICE.search(text)), None)
    if where:
        good.append(f"{where} carries the notice")
    else:
        rows.append(("notice", "look", "", 0, "no page of the server carries it",
                     f'text to use: "{(name or "<name of the server>").upper()} IS NOT APPROVED, SPONSORED, OR ENDORSED BY ROCKSTAR GAMES." and an e-mail address below it'))


def _grouped(rows: list[tuple]) -> list[dict]:
    """One line for each rule, resource, certainty and kind of note, with the number and the next places."""
    groups: dict[tuple, dict] = {}
    for topic, sure, at, line, found, note in rows:
        res = at.split("/", 1)[0]
        place = f"{at}:{line}" if line else at
        g = groups.setdefault((topic, sure, res, note), {"rule": topic, "sure": sure, "at": place, "found": [], "note": note, "count": 0, "also": []})
        g["count"] += 1
        found = short(found, 90)
        if found not in g["found"]:
            g["found"].append(found)
            if place != g["at"]:
                g["also"].append(place)
    out = sorted(groups.values(), key=lambda g: (g["sure"] != "likely", ORDER.index(g["rule"]) if g["rule"] in ORDER else 99, g["at"]))
    for g in out:
        many = len(g["found"])
        g["found"] = ", ".join(g["found"][:6]) + (f" and {many - 6} more" if many > 6 else "")
        g["also"] = g["also"][:3]
        for k in ("also", "at"):
            if not g[k]:
                del g[k]
        if g["count"] == 1:
            del g["count"]
    return out


def sheets(found: list[Resource], out: Path, force: bool = False, most: int = 480) -> tuple[list[str], int]:
    """All pictures and texture files on sheets of 48, because a logo is only seen by looking. -> (sheets, pictures left out)"""
    from .. import pictures

    cells = []
    for r in found:
        for f in r.files:
            p = r.path / f
            if p.suffix.lower() in PICTURES and p.stat().st_size > 1500 and not finders.SKIP.search(f):
                cells.append({"picture": p, "label": Path(f).name, "sub": r.name})
    if not cells:
        return [], 0
    shown = cells[:most]
    names = [f"look_{i // 48 + 1:02}" for i in range(0, len(shown), 48)]
    folder = pictures.folder(out, names, force)
    for i, n in enumerate(names):
        pictures.sheet(shown[i * 48:(i + 1) * 48], folder / f"{n}.png", f"brands, logos, faces? sheet {i + 1} of {len(names)}", 8, 150, 2)
    return [str(folder / f"{n}.png") for n in names], len(cells) - len(shown)


def look(path: str, full: bool = False, only: list[str] = (), pictures_to: str | None = None, force: bool = False) -> dict:
    table = rules()
    unknown = [x for x in only if x.lower() not in table]
    if unknown:
        raise ForgeError(f"no rule of the platform is called {', '.join(unknown)}", f"there are {', '.join(table)}", next=f"fivemforge check {quote(path)} --policy")
    root, found = locate(path)
    server = next((p for p in (root, *root.parents[:1]) if is_server(p)), None)
    found = [r for r in found if r.name not in survey.redm(found)] or found
    until = 0 if full else time.monotonic() + PATIENCE
    texts, rows, good = [finders.Texts(r, until) for r in found], [], []
    for t in texts:
        for find in finders.ALL:
            rows += [(topic, sure, f"{t.res.name}/{f}", line, what, note) for topic, sure, f, line, what, note in find(t)]
    if server:
        _server(server, texts, rows, good)
    wanted = {x.lower() for x in only}
    groups = [g for g in _grouped(rows) if not wanted or g["rule"] in wanted]
    likely = sum(g["sure"] == "likely" for g in groups)
    shown = groups
    if not full:
        size, n = 0, 0
        for g in groups[:14]:
            size += len(dumps(g))
            if size > 3300:
                break
            n += 1
        shown = groups[:max(1, n)]
    used = list(dict.fromkeys(g["rule"] for g in shown))
    locked = {t.res.name: len(t.locked) for t in texts if t.locked}
    out = {
        "advice": len(groups), "likely": likely, "resources": len(found), "verdict": "none: this is advice, the owner of the server decides",
        "findings": shown,
        "rules": {k: {"says": table[k]["rule"], "from": f"{table[k]['document']}, {table[k]['clause']}, {table[k]['document_date']}", "link": table[k]["link"],
                      "do": DO.get(k, "")} for k in used},
    }
    if len(groups) > len(shown):
        rest: dict[str, int] = {}
        for g in groups[len(shown):]:
            rest[g["rule"]] = rest.get(g["rule"], 0) + 1
        out["not_shown"] = {**rest, "how": "--rule <name> shows one kind, --full everything"}
    if good:
        out["good"] = good
    if pictures_to:
        made, left = sheets(found, Path(pictures_to), force)
        out["look_at"] = made or "there are no pictures and no texture files"
        if left:
            out["pictures_left_out"] = left
    out["ask_yourself"] = ASK
    out["not_checked"] = [
        *([f"{len(locked)} resources with files that are encrypted and cannot be read: {', '.join(list(locked)[:6])}. You answer for them all the same (4)"] if locked else []),
        *([f"the names inside {unread} texture files (it stopped after {PATIENCE} seconds): --full reads all"] if (unread := sum(t.unread for t in texts)) else []),
        *([] if pictures_to else ["badges and logos in pictures and textures: look at them with --pictures <folder>"]),
        "sales packages, websites and Discord, models in the game",
    ]
    out["rules_read"] = data.table("platform-rules").source.partition(",")[0] and "2026-12-29; they change: `fivemforge data platform-rules` has the links"
    if not pictures_to:
        out["next"] = f"fivemforge check {quote(path)} --policy --pictures policy_look"
    return out
