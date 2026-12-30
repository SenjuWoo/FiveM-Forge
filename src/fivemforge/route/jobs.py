"""The jobs in one request: `a car dealer and a loading screen` is two. Which one to begin with, and what is no job but a description."""
from __future__ import annotations

import re
from functools import lru_cache

from .ranking import DETAIL, OCCUPATIONS, READ_ONLY_ROUTES, SURE, meant, routes, score
from .reading import FRAMEWORKS, OWN_CORE, UNWANTED, is_fix, plain, several_frameworks, split, tokens, verb

_MARKS = (r"\s*(?:[,;:+&()\n]|(?<!\bincl)(?<!\betc)(?<!\bvs)[.!?](?=\s|$)|(?:^|(?<=[.:;\n]\s))(?:\d{1,2}\b[.)]?|[-*])\s"
          r"|\b(?:and(?! (?:fe)?males?\b| (?:wo)?men\b)|then|also|plus|as well as%s)\b)\s*")
SPLIT = {lang: re.compile(_MARKS % more, re.I) for lang, more in
         (("en", ""), ("de", "|und|sowie|dann|danach|au(?:ß|ss)erdem"), ("es", "|y|e|luego|despu[eé]s|tambi[eé]n|adem[aá]s"))}
# Words that ask for something without saying what.
EMPTY = set("""
    add make create new build put install setup get give take show see find load start stop run use open write move ship keep want replace
    change version system script file real old different stand place city
""".split())
# A condition on the thing that is asked for, what somebody has or did already, and what shall not be there: none is a job.
CONDITION = re.compile(r"\bhere(?:'?s| is| are)\b|\b(?:should(?:n'?t| not)|must(?:n'?t| not))\b", re.I)
GIVEN = re.compile(r"\W*(?:(?:i|we|somebody|someone) (?:already |only |just )?(?:have|got|don'?t have|put|made|bought|(?!need)\w{3,}ed)"
                   r"|(?:they|it|he|she) (?:are|is|was|were))\b", re.I)
WITHOUT = re.compile(r"\W*(?:no|not|without)\b", re.I)
ITS_OWN = re.compile(r"\b(?:an?|the|my|our|one)\s", re.I)
PRONOUN = re.compile(r"\b(?:it|them)\b", re.I)
A_SCRIPT = re.compile(r"\b(?:an?|need|want|make|create|build|write|code) .*\b(?:script|skript|scrip|system|minigame|where (?:u|you|players|people|ppl))\b", re.I)


@lru_cache(maxsize=128)
def _pieces(text: str) -> list[tuple[str, str]]:
    """[(a piece as it was written, the same in plain English)]; one row for a request that asks for one thing."""
    text = UNWANTED.sub(" ", text)
    said, lang, _ = plain(text)
    out = [re.sub(r"\s+(?:that|thats|which|but|is|que|es|dass?|ist)$", "", p) for p in SPLIT[lang].split(text) if p]
    out = [(p, plain(p, lang)[0]) for p in out]
    out = [(p, s) for p, s in out if tokens(s)]
    return out if len(out) > 1 else [(text, said)]


def parts(text: str) -> list[str]:
    """The pieces of a request that asks for several things: `a car dealer and a loading screen`."""
    out = [p for p, _ in _pieces(text)]
    return out if len(out) > 1 else []


# What comes before the rest of the work, and what after it.
STAGE = {"survey": 0, "make-server": 1, "own-framework": 1, "choose-framework": 1, "server-database": 3, "custom-framework": 3,
         "vehicle-new": 4, "vehicle-model": 4, "mlo-build": 4, "secure-script": 6, "protect-server": 6, "server-update": 7, "server-config": 7,
         "server-production": 7, "finish-script": 8, "hand-over": 8, "escrow": 8, "publish-server": 9}
# Routes whose steps hold the work of others already.
HOLDS = {"own-framework": {"make-server", "script-for-own-core", "custom-framework", "choose-framework"},
         "clothing-model": {"clothing-pack", "clothing-merge", "clothing-texture"}}


def stage(route: str, others) -> int:
    """A backup comes before the work on a server that exists, and after a new one is made."""
    if route == "server-backup":
        return 8 if {"make-server", "own-framework", "server-production"} & set(others) else 2
    return STAGE.get(route, 5)


@lru_cache(maxsize=64)
def _subject(word: str, server: bool) -> frozenset[str]:
    """The routes one word stands for: it is their name, or four in ten of their phrases are about it: `mugshot`, `radio`; `room` stands
    for none. For a whole server also the word that only one route knows: `dangerous`."""
    know = [r for r in routes()[0] if word in r["words"]]
    return frozenset(r["it"]["id"] for r in know if server and len(know) == 1 or word == r["it"]["id"].removesuffix("s")
                     or sum(word in p for p, _, _ in r["phrases"]) >= 0.4 * len(r["phrases"]))


HEAD = re.compile(r"\s(?:with|that|which|where|for|on|from)\s", re.I)


def _one(part: str, area: str, server: bool) -> tuple[list[tuple[float, dict]], set[str]]:
    """(routes that surely fit one piece, its subject)."""
    ranked, u = score(part)
    topic = {w for w in u["words"] if w not in EMPTY}
    if len(topic) == 1 and not u["fix"] and (len(u["words"]) == 1 or ranked[0][0] < 0.97):
        ranked = [x for x in ranked if x[1]["id"] in _subject(*topic, server)] if not u["unknown"] else []
        ranked.sort(key=lambda x: x[1]["id"].split("-")[0] != area)
    elif len(ranked) > 1 and ranked[0][0] - ranked[1][0] < 0.03 and len(u["words"]) < 2:
        ranked = []
    return ranked if ranked and ranked[0][0] > 0.55 else [], topic


def _no_job(p: str, text: str, first: bool, count: int) -> bool:
    return bool(CONDITION.search(p) or WITHOUT.match(p) or GIVEN.match(p) and (not first or count == 2 and is_fix(plain(text)[0])))


@lru_cache(maxsize=32)
def jobs(text: str) -> tuple[list[tuple[str, dict, float]], list[str]]:
    """([(part, route, score)], [parts without a route]): the pieces that are a job of their own, one per route, as they were written."""
    out, lost, whole, before = [], [], score(text)[0][:1], ""
    server = bool(whole) and STAGE.get(whole[0][1]["id"], 5) < 3
    pieces = _pieces(text)
    many = len(pieces) > 1
    for raw, p in pieces:
        inside, before = "where" in split(before), p     # `a gym where you train and get faster`: one thing
        if server and len(split(p)) < 4:
            p = PRONOUN.sub("the server", p)     # `take over a server: map it, update it`
        if _no_job(p, text, not out, len(pieces)):
            continue
        area = _kind((out[-1][1] if out else whole[0][1] if whole else {"id": ""}))
        ranked, topic = _one(p, area, server)
        if not ranked and (head := HEAD.split(p)[0]) != p:
            ranked, topic = _one(head, area, server)
        if not topic or topic <= OCCUPATIONS:
            continue
        if not ranked:
            if many and verb(p) and len(topic) > 1 and not score(p)[1]["unknown"]:
                lost.append(raw)     # it asks for something, in words that are known, and still no route is sure
            continue
        # A bare word in a list describes the thing in front of it, unless a whole server is described: `a police car (siren, livery)`.
        bare = bool(DETAIL.match(p) or not ITS_OWN.search(p) and (inside or PRONOUN.search(p) or not verb(p)))
        points, it = ranked[0]
        if bare and many and STAGE.get(it["id"], 5) < 3 and not (OWN_CORE.search(p) and not re.search(r"\b(?:its|their|this|that)\b", p)):
            continue
        server = server or STAGE.get(it["id"], 5) < 3
        if bare and not server and not (len(topic) > 1 and points > 0.9) and area != _kind(it):
            continue
        if it["id"] not in [x["id"] for _, x, _ in out]:
            out.append((raw, it, points))
        out += _detail(p, it, server, {x["id"] for _, x, _ in out})
    held = set().union(*(HOLDS.get(it["id"], ()) for _, it, _ in out))
    return _for_both(text, pieces, [x for x in out if x[1]["id"] not in held], lost)


def _kind(it: dict) -> str:
    return it["id"].split("-")[0]


def _detail(p: str, it: dict, server: bool, known: set[str]) -> list[tuple[str, dict, float]]:
    """What the description of a thing asks for as well: `a car with 3 liveries`."""
    more = DETAIL.split(p, maxsplit=1)[-1]
    return [(more.strip(), x, points) for points, x in _one(more, _kind(it), server)[0][:1] if _kind(x) == _kind(it) and x["id"] not in known]


def _for_both(text: str, pieces: list[tuple[str, str]], out: list, lost: list[str]) -> tuple[list, list[str]]:
    """A long wish that names two frameworks also asks for a script that runs on both."""
    if several_frameworks(plain(text)[0]) != ["bridge"] or len(pieces) < 3 or any("framework" in it["id"] for _, it, _ in out):
        return out, lost
    named = [raw for raw, p in pieces if any(w in FRAMEWORKS for w in split(p))][-1:]
    return [*out, ((named or [text])[0], _route("multi-framework"), 1.0)], [p for p in lost if p not in named]


def _route(name: str) -> dict:
    return next(r["it"] for r in routes()[0] if r["it"]["id"] == name)


def several(text: str, first: dict) -> list[tuple[str, dict]]:
    """[(part, route)] for the jobs in a mixed request that go another way than the first route, in the order of work."""
    known = next((r["words"] for r in routes()[0] if r["it"]["id"] == first["id"]), frozenset())
    out = [(p, it) for p, it, _ in jobs(text)[0] if it["id"] != first["id"] and it["id"] not in HOLDS.get(first["id"], ())
           and not (len(t := set(meant(p)["words"]) - EMPTY) == 1 and t <= known and STAGE.get(first["id"], 5) > 0)]
    return sorted(out, key=lambda x: stage(x[1]["id"], [first["id"]]))


def rank(text: str) -> tuple[list[tuple[float, dict]], dict]:
    """Routes by score, best first, and what was understood. Of several jobs in one request the one to begin with leads."""
    out, u = score(text)
    out = list(out)
    if found := jobs(text)[0] if out else []:
        out = _begin(text, found, out)
    if out and out[0][0] < SURE and not u["fix"] and not u["ask"]:
        out = _thing_itself(text, out)
    if len(out) > 1 and len(u["words"]) <= 5 and verb(plain(text)[0]) != "make" and out[0][0] < 0.85 and out[0][1]["id"] not in READ_ONLY_ROUTES:
        near = next((i for i, (s, it) in enumerate(out[1:4], 1) if it["id"] in READ_ONLY_ROUTES and out[0][0] - s <= 0.025), 0)
        if near:
            out.insert(0, out.pop(near))     # to look first does no harm
    return out, u


def _begin(text: str, found: list[tuple[str, dict, float]], out: list[tuple[float, dict]]) -> list[tuple[float, dict]]:
    if out[0][0] > 1.0 and not parts(text):
        return out      # one thing, and a route knows it as a whole: `test my script without the game`
    ids = [it["id"] for _, it, _ in found]
    _, it, points = min(found, key=lambda x: min(5, stage(x[1]["id"], ids)) if x[1]["id"] != "server-backup" else 5)
    better = max(0.8, out[0][0] + 0.05) if len(parts(text)) < 3 else max(0.55, out[0][0])
    if len(ids) > 1 and out[0][1]["id"] in ids or points > better:
        return [(max(points, out[0][0]), it)] + [x for x in out if x[1]["id"] != it["id"]]
    return out


def _thing_itself(text: str, out: list[tuple[float, dict]]) -> list[tuple[float, dict]]:
    """The thing without what describes it; an idea no route knows is still a script to write."""
    said = plain(text)[0]
    main = score(DETAIL.split(said)[0])[0][:1]
    if main and main[0][0] > 0.8:
        return main + [x for x in out if x[1]["id"] != main[0][1]["id"]]
    if A_SCRIPT.search(said):
        return [(max(SURE, out[0][0]), _route("new-script"))] + [x for x in out if x[1]["id"] != "new-script"]
    return out
