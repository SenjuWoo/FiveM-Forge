"""find: a thing of the game by what somebody calls it."""
from __future__ import annotations

import re

from .. import data, finder
from ..registry import arg, command
from ..util import ForgeError, shell_word

LOOK = {"props": "vanilla preview {} --out look.png", "vehicles": "vanilla preview {} --out look.png", "weapons": "vanilla preview {} --out look.png", "people": "ped view {} --out look.png"}


@command("find", "A prop, person, car, animation, sound, effect, icon, colour, key or place of the game by what you call it, with sizes and the code", "look up",
         args=[arg("words", nargs="*", help="what it is, in your words: English, German or Spanish"),
               arg("--kind", choices=[*finder.SOURCES], help="only this list; without it the words decide: `sound of ...`, `... animation`, `icon for ...`"),
               arg("--size", help="props: longest side in metres, `0.2-1` or `2`"),
               arg("--limit", type=int, default=5, help="how many kinds of it (5); variants of one model count once")],
         examples=['fivemforge find "a big red neon sign"', 'fivemforge find "sound of a cash register"', 'fivemforge find "mann der an der wand lehnt"',
                   "fivemforge find bench --size 1-2.5"])
def find(a) -> dict:
    text = " ".join(a.words).strip()
    if not text:
        return {"finds": {k: data.CATALOG[finder.TABLE[k]].title for k in finder.SOURCES}, "next": 'fivemforge find "cash register"'}
    r = finder.find(text, a.kind, max(1, min(a.limit, 40)), _metres(a.size))
    if not r["hits"]:
        near = finder.nearest(text)
        return {"ok": False, "query": text, "note": "no list of the game has a name like that" + (f"; it does not know: {', '.join(r['dropped'])}" if r["dropped"] else ""),
                **({"try": near} if near else {}), "next": f"fivemforge find {shell_word(near[0])}" if near else f"fivemforge search {shell_word(text)}"}
    kind, hits = r["kind"], r["hits"]
    out = {"query": text, "kind": kind, "hits": hits}
    if r["dropped"]:
        out["left_out"] = f"nothing is called {' or '.join(r['dropped'])}: these fit the rest"
    if r["weak"]:
        out["note"] = "a weak match: say it in one or two plain nouns"
    if r["also"]:
        out["also"] = r["also"]
    if r["away"]:
        out["not_asked"] = f"{', '.join(r['away'])}: not on this PC and no connection; `fivemforge data {r['away'][0]}` fetches it"
    if use := _use(r["table"], hits[0]):
        out["use"] = use
    names = [h["name"] for h in hits if "name" in h]
    if kind in LOOK:
        out["sure"] = "found by its name, nobody looked at it: make the picture before you use it"
        out["next"] = "fivemforge " + LOOK[kind].format(" ".join(names if kind != "people" else names[:1]))
    elif "clip" in hits[0]:
        out["sure"] = "found by its name: watch it before you use it"
        out["next"] = f"fivemforge anim play {hits[0]['dict']} {hits[0]['clip']}"
    elif kind == "sounds":
        out["sure"] = "found by its name: listen in the game, or make one: `fivemforge audio make`"
        out["next"] = f"fivemforge data sounds {shell_word(hits[0]['name'])}"
    else:
        word = hits[0].get("name") or hits[0].get("place") or hits[0].get("voice") or hits[0].get("effect")
        out["next"] = f"fivemforge data {r['table']} {shell_word(word)}"
    return out


def _metres(text: str | None) -> tuple[float, float] | None:
    if not text:
        return None
    m = re.fullmatch(r"(\d+(?:\.\d+)?)(?:\s*-\s*(\d+(?:\.\d+)?))?\s*m?", text.strip().replace(",", "."))
    if not m or m[2] and float(m[2]) < float(m[1]):
        raise ForgeError(f"--size {text!r} is not a size", "metres, one number or from-to: --size 0.2-1", next="fivemforge find bench --size 1-2.5")
    return (float(m[1]), float(m[2])) if m[2] else (float(m[1]) * 0.8, float(m[1]) * 1.25)


def _use(table: str, hit: dict) -> str:
    """How a script uses the first hit, with its own names in the call."""
    text = data.USE.get(table, "")
    for word in ("set", "dict", "clip", "effect", "name"):
        if word in hit:
            text = text.replace(f"`{word}`", f"`{hit[word]}`")
            text = re.sub(rf"(?<=[(, ]){word}(?=[,)])", lambda _, w=word: f"'{hit[w]}'", text)
    number = hit.get("id", hit.get("value"))
    return re.sub(r"(?<=[(, ])(?:id|value)(?=[,)])", str(number), text) if number is not None else text
