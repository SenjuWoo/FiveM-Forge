"""What a request says: English words, each folded into the one word that stands for its idea, and what surrounds them.

Framework names are context, not topic, and one that is named to be left out (`not qb or esx`) counts for nothing. Requests and the phrases
of the routes go through the same steps, so a German phrase in a route meets a Spanish request.
"""
from __future__ import annotations

import difflib
import re
from functools import lru_cache
from pathlib import Path

from .. import guides
from ..prepared import prepared
from ..util import KNOWLEDGE, load_json
from . import names, words

FRAMEWORKS = {"esx": "esx", "esxlegacy": "esx", "extended": "esx", "qb": "qbcore", "qbcore": "qbcore", "qbus": "qbcore", "qbx": "qbox", "qbox": "qbox",
              "ox_core": "ox", "oxcore": "ox", "nd": "nd", "ndcore": "nd", "standalone": "standalone"}
FW = "(?:%s)" % "|".join(map(re.escape, sorted(FRAMEWORKS, key=len, reverse=True)))
EDITIONS = {"enhanced": "enhanced", "legacy": "legacy"}
# Everything that decides what a word means: a table made of words is made anew when one of these changes.
SOURCES = [words.FOLDER, KNOWLEDGE / "guides", guides.__file__, *(Path(__file__).with_name(f"{x}.py") for x in ("reading", "words", "names", "cards", "ranking"))]


@lru_cache(maxsize=1)
def english() -> dict:
    """knowledge/route/english.json, ready to look words up in: {same: {word: idea}, texts, filler, known}."""
    return prepared("route-english", SOURCES, _english)


def _english() -> dict:
    raw = load_json(words.FOLDER / "english.json")
    same = {w: idea for idea, typed in raw["ideas"].items() for w in [idea, *typed.split()]} | {w: w for w in raw["own_words"].split()}
    filler = set(raw["filler"].split()) | guides.STOP
    spelled = {w for g in guides.guides().values() for w in re.findall(r"[a-z]{3,}", g["body"].lower())}
    return {"same": same, "texts": {k: v.split() for k, v in raw["texts"].items()}, "filler": filler, "spelled": spelled,
            "known": spelled | filler | set(same) | {w for k in raw["phrases"] for w in k.split()}}


UNWANTED = re.compile(r"\b(?:not|no|dont want|don'?t want|without|instead of|rather than|kein|ohne|sin)\s+(?:(?:for|on|with|use|using|an?|the|any)\s+)*"
                      rf"({FW}\b(?:\s*(?:,|/|\bor\b|\band\b|\bnor\b|\boder\b|\bni\b)\s*{FW}\b)*)"
                      # what it shall not be like is no subject either: `a hud that does not look like every other qbcore server`
                      r"|\b(?:not|nicht|n'?t)\s+(?:\w+\s+){0,2}(?:like|wie|usual)\b[^,.;:]*", re.I)
FIX = set("""
    fix fixes fixing broken break breaks bug bugs bugged error crash fail fails failed failing missing invisible stuck wrong nil issue issues
    problem problems repair solve debug troubleshoot disappear disappears disappeared flicker flickers flickering falling fall falls undefined
    never stopped slow lag leak unknown couldnt denied black pink purple white floating float hole holes gone dark clips lost vanished reset resets
""".split())
_DOES = (r"(?:work|load|show|open|start|spawn|appear|save|play|connect|join|render|fire|respond|stream|move|enter|close|blink|update|sync|"
         r"change|stay|fit|react|count|sound)\w*")
NOT = re.compile(
    r"\b(?:not|n't|no longer|doesn'?t|don'?t|won'?t|can'?t|cannot|isn'?t|aren'?t|stopped|never)\b.{0,24}\b(?:see|find|do|get|hear|use|" + _DOES + r")\b"
    r"|\b" + _DOES + r" (?:not|no longer|never)\b|\bdoes nothing\b", re.I)
MAKE = set("make create build add write generate new put set setup design model want replace change convert open show play".split())
ASK = set("""
    id ids name names list code codes hash hashes numbers spawncode value values coordinate coordinates coords parameters params arguments
    signature native natives meaning means mean index flag flags
""".split())


def fold(w: str) -> str:
    """The one word that stands for this one."""
    same = english()["same"]
    if w in same:
        return same[w]
    for cut, end in (("s", ""), ("ing", ""), ("ing", "e"), ("ed", ""), ("ed", "e"), ("es", ""), ("er", ""), ("est", "")):
        if len(w) > len(cut) + 2 and w.endswith(cut) and w[: -len(cut)] + end in same:
            return same[w[: -len(cut)] + end]
    if len(w) > 4 and w.endswith("ies"):
        return w[:-3] + "y"
    return w[:-1] if len(w) > 3 and w.endswith("s") and not w.endswith(("ss", "us", "is")) else w


# Where a thing goes says nothing about what it is: `a ban list for my server`.
PLACE = re.compile(r"\b((?:on|for|in|to|into|onto) (?:my|our|the|a|an) (?:\w+ ){0,2})server\b"
                   r"(?! (?:side|console|log|logs|list|name|cfg|build|script|settings)\b)")
OWN_CORE = re.compile(r"\b(?:own|homemade|selfmade|custom|private) (?:\w+ )?(?:framework|framwork|core)\b|\b(?:homemade|selfmade) (?:system|base)\b")
NATIVE = re.compile(r"\b(?:[A-Z][a-z0-9]+[A-Z][A-Za-z0-9_]*|N_0x\w+)\b")
HASH = re.compile(r"(?<![\w.])(?:-?\d{8,10}|0x[0-9a-f]{8})(?![\w.])", re.I)
QUESTION = re.compile(r"^\s*(?:what|which|where|who|trace)\b|\bwho\s+(?:calls|fires|triggers|emits|handles|listens|uses|owns)\b", re.I)


def _is_native(name: str) -> bool:
    from .. import natives
    return name in natives.index()["by_lua"]


@lru_cache(maxsize=256)
def plain(text: str, lang: str = "") -> tuple[str, str, tuple]:
    """(the request in plain English words with its punctuation, its language, the game's names in it as (kind, name))."""
    text = UNWANTED.sub(" ", text)
    text = NATIVE.sub(lambda m: " native " if m[0].lower() not in english()["same"] and _is_native(m[0]) else m[0], text)
    lang, text = words.english(HASH.sub(" hash ", text), english()["known"], lang)
    text, found = names.fold(text)
    return text, lang, tuple(found.items())


def split(text: str) -> list[str]:
    """The words of plain text, with what several of them say as one put together."""
    text = re.sub(r"\b\d+ ?(?:km/?h|kmh|kph|mph)\b|\btop speed\b", "topspeed", re.sub(r"\blos santos\b", " ", text.lower()))
    text = PLACE.sub(r"\1", re.sub(r"\b(test|dev|local|live|game)server\b", r"\1 server", re.sub(r"\b(home|self) (made)\b", r"\1\2", text)))
    text = re.sub(r"\b\d+\.[1-9]\d*\s?ms\b", " ms ", re.sub(r"\b0\.0\d*\s?ms\b", " ", text))
    text = re.sub(r"\bfrom (?:nothing|zero|the ground up)\b", "from scratch", text)
    text = re.sub(r"\b(?:(?:too|so|very) (?:big|large|heavy)|(?:over|above|more than) \d+ ?(?:mb|mib))\b", "oversized", text.replace("24/7", "supermarket"))
    text = re.sub(r"\b(?:see|sees|seeing) (?:eachother|one an ?other)\b", "bucket", text)
    text = re.sub(r"\bmap (?:it|everything)\b|\bmap of (?:what'?s|what is|how|everything)\b", "survey", text.replace("player object", "playerdata"))
    out = re.findall(r"c#|ox_\w+|[a-z0-9]+(?:'[a-z]+)?", re.sub(r"\b(back|set) (up)\b", r"\1\2", OWN_CORE.sub("ownframework", text)))
    return [w.removesuffix("'s").removesuffix("'") for w in out if not (w.isdigit() and len(w) < 3)]


VERBS = {
    v: kind
    for kind, vs in {
        "make": "add make create new build put install setup write generate",
        "read": "get read find show list see trace inspect search lookup locate",
        "give": "give take remove",
        "change": "change replace edit tune convert restyle redesign tidy polish improve refactor rename clean",
    }.items()
    for v in vs.split()
}


def verb(text: str) -> str | None:
    """What kind of act a phrase names first; it settles a tie such as `add a job` and `get the job`."""
    return next((VERBS[w] for w in split(text) if w in VERBS), None)


def tokens(text: str) -> list[str]:
    """Folded words of plain text without filler and framework names."""
    filler = english()["filler"]
    return _context([fold(w) for w in split(text) if w not in filler and w not in FRAMEWORKS]) + several_frameworks(text)


def _context(ideas: list[str]) -> list[str]:
    """`slow` is a car that drives slowly, or a server that lags."""
    return ideas if "vehicle" in ideas or "slow" not in ideas else ["lag" if w == "slow" else w for w in ideas]


MOVE = re.compile(rf"\b{FW}(?: \S+){{0,5}}? (?:to|into|but|now)(?: \S+){{0,5}}? {FW}\b")


def several_frameworks(text: str) -> list[str]:
    """`esx to qbox` is a conversion, `esx and qbox` a script for both, `esx or qbox` a choice."""
    said, filler = split(re.sub(r"\s2\s|->", " to ", text)), english()["filler"]
    found = {FRAMEWORKS[w] for w in said if w in FRAMEWORKS}
    if (found or "framework" in said) and (re.search(r"\b(?:vs|versus|better|difference|should (?:i|we))\b", text)
                                           or "or" in said and not any(w not in FRAMEWORKS and w not in filler for w in said)
                                           or re.match(rf"\W*{FW}\W+or\W+{FW}\b", text)):
        return ["choose"]
    return [] if len(found) < 2 else ["convert"] if MOVE.search(" ".join(said)) else ["bridge"]


LACKS = re.compile(r"\bno (?:textures?|sounds?|collisions?|wheels|lights?|icon|name)\b")


def is_fix(text: str) -> bool:
    return bool(NOT.search(text) or LACKS.search(text)) or any(w in FIX or fold(w) in FIX for w in split(text))


def understand(text: str, weight: dict[str, float], vocabulary: dict[str, str]) -> dict:
    """{words, unknown, framework, edition, fix, ask, corrected, language, names} of a request; `weight` knows the words of the routes."""
    said, lang, found = plain(text)
    known, unknown, corrected, fw, edition = [], [], {}, [], None
    e = english()
    for w in split(said):
        if w in FRAMEWORKS:
            fw.append(FRAMEWORKS[w])
            continue
        if w in EDITIONS:
            edition = EDITIONS[w]
        f = fold(w)
        if w in e["filler"] or f not in weight and w.isdigit():
            continue
        if f not in weight and len(w) > 3 and w not in e["spelled"]:
            near = [x for x in vocabulary if x[0] == w[0] and sorted(x) == sorted(w)] or difflib.get_close_matches(
                w, [x for x in vocabulary if x[0] == w[0] or x[1:2] == w[:1]], 1, 0.83 if lang == "en" else 0.9)
            if near and vocabulary[near[0]] in weight:
                corrected[w] = near[0]
                f = vocabulary[near[0]]
        (known if f in weight else unknown).append(f)
    known = _context(known)
    known += [w for w in several_frameworks(said) if w in weight]
    return {"words": list(dict.fromkeys(known)), "unknown": list(dict.fromkeys(unknown)), "framework": list(dict.fromkeys(fw)), "edition": edition,
            "fix": is_fix(said), "ask": bool(ASK & set(split(said)) or HASH.search(text) or QUESTION.match(said)), "corrected": corrected,
            "language": lang, "names": dict(found)}
