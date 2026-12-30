"""atlas: what can be made, what a word means, and the way there."""
from __future__ import annotations

from .. import atlas
from ..registry import arg, command
from ..util import shell_word, short


@command("atlas", "Everything that can be made for FiveM: what a word means, how it is done, what is easy and hard, what costs money, which commands come first", "start",
         args=[arg("words", nargs="*", help="a word (ytyp), a question, an idea in one sentence, a group (maps) or a question by its name (tree interior); nothing: the whole map")],
         examples=['fivemforge atlas "what is a ytyp"', 'fivemforge atlas "a bank robbery with a getaway car"', "fivemforge atlas maps", "fivemforge atlas tree interior", 'fivemforge atlas "was ist ein mlo"'])
def show(a) -> dict:
    text = " ".join(a.words).strip()
    if not text:
        return {"groups": {g: f"{p['title']} ({len(p['entries'])}): {p['about']}" for g, p in atlas.groups().items()},
                "questions": {t["id"]: t["question"] for t in atlas.trees()},
                "pictures": {p["id"]: p["title"] for p in atlas.pictures()},
                "note": "`atlas <group>` lists its words, `atlas tree <question>` leads by answers, `atlas picture <name>` draws how things hang together",
                "next": "fivemforge atlas tree begin"}
    first, _, rest = text.partition(" ")
    if first in ("tree", "picture"):
        return _tree(rest) if first == "tree" else _picture(rest)
    if part := atlas.groups().get(text.lower()):
        return {"group": part["title"], "entries": {e["term"]: short(e["plain"], 95) for e in part["entries"]}, "next": f"fivemforge atlas {shell_word(part['entries'][0]['term'])}"}
    if t := atlas.tree(text):
        return _tree(t["id"])
    whole, parts = atlas.find(text), atlas.parts(text)
    if len(parts) > 1 and not atlas.exact(text):
        return _idea(text, parts)
    if whole:
        return _entry(whole[0], whole[1:4])
    near = atlas.near(text)
    idea = len(text.split()) > 2  # words that merely look alike say nothing about a whole sentence
    return {"ok": False, "query": text, "note": "the atlas has no entry with these words", **({"near": near} if near else {}),
            "next": f"fivemforge plan {shell_word(text)}" if idea else f"fivemforge atlas {shell_word(near[0])}" if near else f"fivemforge search {shell_word(text)}"}


def _entry(e: dict, others: list[dict]) -> dict:
    steps = atlas.runs(e["run"])
    out = {"what": e["term"], "is": e["plain"], "how": e["how"], "easy": e["easy"], "hard": e["hard"], "buy_or_ask": e.get("cost"), "example": e["example"], "steps": steps,
           "files": e.get("files"), "limits": e.get("limits"), "traps": e.get("traps"), "read": atlas.runs([f"guide {g}" for g in e["guides"]]),
           "goes_with": {x["id"]: x["term"] for x in map(atlas.entries().get, e.get("see", ()))},
           "also_meant": {x["id"]: x["term"] for x in others}}
    tree = next((t for t in atlas.trees() if any(e["id"] in w.get("see", ()) for w in t["ways"]) and t["id"] not in ("begin", "ending", "broken")), None)
    if tree:
        out["not_sure_which_way"] = f"fivemforge atlas tree {tree['id']}"
    return {**{k: v for k, v in out.items() if v}, "next": (steps or [f"fivemforge search {shell_word(e['term'])}"])[0]}


def _idea(text: str, parts: list[dict]) -> dict:
    """An idea made of several things: each in one line with its first step."""
    return {"idea": text, "made_of": [{"what": e["term"], "is": e["plain"], "hard": e["hard"], "first": (atlas.runs(e["run"]) or [""])[0], "more": f"fivemforge atlas {e['id']}"} for e in parts[:6]],
            "note": "one part after the other, each tried before the next begins", "next": f"fivemforge plan {shell_word(text)}"}


def _tree(name: str) -> dict:
    t = atlas.tree(name) if name else None
    if not t:
        every = {t["id"]: t["question"] for t in atlas.trees()}
        return {**({"ok": False, "note": f"no question is called {name!r}"} if name else {}), "questions": every, "next": f"fivemforge atlas tree {next(iter(every))}"}
    ways = [{"when": w["when"], "then": w["then"], "run": atlas.runs(w["run"]), **({"about": [f"fivemforge atlas {i}" for i in w["see"]]} if w.get("see") else {})} for w in t["ways"]]
    return {"question": t["question"], "ways": ways, "next": next((r for w in ways for r in w["run"]), "fivemforge atlas")}


def _picture(name: str) -> dict:
    every = {p["id"]: p for p in atlas.pictures()}
    p = every.get(name)
    if not p:
        return {**({"ok": False, "note": f"no picture is called {name!r}"} if name else {}), "pictures": {i: p["title"] for i, p in every.items()}, "next": f"fivemforge atlas picture {next(iter(every))}"}
    return {"title": p["title"], "picture": p["text"].split("\n"), "about": {i: atlas.entries()[i]["term"] for i in p["about"]}, "next": f"fivemforge atlas {p['about'][0]}"}
