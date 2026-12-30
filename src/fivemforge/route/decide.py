"""What to answer: the steps when it is sure, a choice when several routes could be meant, a question when nothing is named, the truth when the
forge has no tool for it. Never sure and wrong: a doubt costs one more command, a wrong route costs an evening.
"""
from __future__ import annotations

import re
from functools import lru_cache

from .. import errors
from . import cards
from .jobs import EMPTY, rank
from .ranking import known_part
from .reading import FIX

SURE = 0.80      # chosen on 700 labelled requests: half of them get the steps at once, 3 in 100 get wrong ones
WEAK = 0.60      # below this the general way is offered as well
LINES = 5        # of a choice
# Words that say what kind of help is wanted, but not with what.
VAGUE = EMPTY | FIX | {"player", "error", "beginner", "better", "finish", "work", "game", "everything", "pretty", "question"}


def decide(text: str) -> dict:
    """{kind: do|choose|ask|gap, offered: [route ids, best first], ranked, understood}."""
    ranked, u = rank(text)
    if route := _word_for_word().get(_bare(text)):
        ranked = [(1.5, route), *(x for x in ranked if x[1]["id"] != route["id"])]
        return {"kind": "gap" if route.get("gap") else "do", "offered": [it["id"] for _, it in ranked[:LINES]], "ranked": ranked, "understood": u}
    if ranked and u["fix"] and _quotes_an_error(text):
        ranked.sort(key=lambda x: x[1]["id"] != "read-error")
        return {"kind": "do", "offered": ["read-error", *(it["id"] for _, it in ranked[1:LINES])], "ranked": ranked, "understood": u}
    out = {"ranked": ranked, "understood": u, "scores": [round(s, 2) for s, _ in ranked[:4]]}
    if not ranked or ranked[0][0] < 1 and not set(u["words"]) - VAGUE:       # 1 and more: a phrase of the route nearly word for word
        return {"kind": "ask", "offered": [it["id"] for _, it in ranked[:3]], **out}
    top = ranked[0][1]
    sure = _confidence(ranked, u) >= SURE
    if top.get("gap") and sure:
        return {"kind": "gap", "offered": top["nearest"], **out}
    return {"kind": "do" if sure else "choose", "offered": _offer(ranked, u), **out}


def _bare(text: str) -> str:
    return " ".join(re.findall(r"\w+", text.lower()))


@lru_cache(maxsize=1)
def _word_for_word() -> dict[str, dict]:
    """{a phrase of a route: the route}. `what now` holds no word that says anything, and is clear all the same."""
    out: dict[str, dict] = {}
    twice = set()
    for it in cards.wishes():
        for p in {_bare(p) for p in (*it["match"], *cards.cards()[it["id"]]["also"])}:
            twice |= {p} if p in out else set()
            out[p] = it
    return {p: it for p, it in out.items() if p not in twice}


def _confidence(ranked: list[tuple[float, dict]], u: dict) -> float:
    """How often a route like this one is right, 0 to about 1.2: fitted to requests somebody had labelled by hand."""
    best, top = ranked[0]
    lead = best - (ranked[1][0] if len(ranked) > 1 else 0)
    route, phrase = known_part(top["id"], u)
    return 0.15 + 0.2 * best + 0.36 * lead + 0.22 * route + 0.07 * phrase + 0.06 * len(u["words"]) - 0.07 * len(u["unknown"])


def _offer(ranked: list[tuple[float, dict]], u: dict) -> list[str]:
    """The routes to choose from. When none fits well, the third is the general one for this kind of request: an idea is a script to write."""
    ids = [it["id"] for _, it in ranked[:LINES]]
    if ranked[0][0] >= WEAK or u["ask"]:
        return ids
    spare = "does-nothing" if u["fix"] else "new-script"
    return ids if spare in ids[:3] else [*ids[:2], spare, *(i for i in ids[2:] if i != spare)][:LINES]


def _quotes_an_error(text: str) -> bool:
    """The error table knows the request itself: somebody pasted what the console said."""
    return any(row.get("general") or len(row["match"]) > 15 for _, row, _ in errors.fitting(text, pasted=True))
