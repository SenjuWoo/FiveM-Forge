"""What a route needs besides its steps, so that a person can choose it and a clumsy wish finds it.

knowledge/route/cards/*.json    {"<route id>": {"if": "one sentence: when this is the right one", "also": ["how people really say it", ...],
                                 "not": "words that lead somewhere else"}}
knowledge/route/areas.json      the menu: {"<area>": {"title": "...", "routes": [ids, best known first]}}
knowledge/route/gaps.json       wishes without a finished tool: {"gap-<name>": {"title", "match": [phrases], "say": "what is true",
                                 "nearest": [routes that help], "by_hand": [what stays for people]}}

The cards lie apart from knowledge/intents, so whoever owns a route changes it without touching this. A route may carry `if`, `also` and `not`
itself: then those count, and the phrases of both. A card for a route that does not exist is ignored; a route without a card is shown by its title.
"""
from __future__ import annotations

from functools import lru_cache

from .. import guides
from ..prepared import prepared
from ..util import load_json
from .words import FOLDER


@lru_cache(maxsize=1)
def cards() -> dict[str, dict]:
    """{route id: {if, also, not}} of every route there is."""
    return prepared("route-cards", [FOLDER, FOLDER / "cards", guides.INTENTS, __file__], _cards)


def _cards() -> dict[str, dict]:
    written: dict[str, dict] = {}
    for f in sorted((FOLDER / "cards").glob("*.json")):
        written.update(load_json(f))
    out = {}
    for it in wishes():
        card = written.get(it["id"], {})
        out[it["id"]] = {"if": it.get("if") or card.get("if") or it["title"], "also": [*it.get("also", []), *card.get("also", [])],
                         "not": f"{it.get('not', '')} {card.get('not', '')}".split()}
    return out


@lru_cache(maxsize=1)
def areas() -> dict[str, dict]:
    """The menu. A route no area names goes to the area that holds most routes of its file, so nothing is ever left out."""
    raw = load_json(FOLDER / "areas.json")
    known = {it["id"]: it for it in guides.intents()}
    out = {k: {"title": a["title"], "routes": [r for r in a["routes"] if r in known]} for k, a in raw.items()}
    home = {r: k for k, a in out.items() for r in a["routes"]}
    for i, it in known.items():
        if i not in home:
            near = [home[x] for x, other in known.items() if x in home and other.get("file") == it.get("file")]
            out[max(set(near), key=near.count) if near else next(iter(out))]["routes"].append(i)
    return {k: a for k, a in out.items() if a["routes"]}


@lru_cache(maxsize=1)
def wishes() -> list[dict]:
    """Every route, and behind them the wishes without a finished tool: rows with `gap`, `say`, `nearest` and `by_hand` instead of steps."""
    return [*guides.intents(), *({"id": k, "gap": True, "file": "gaps", "steps": [], **g} for k, g in load_json(FOLDER / "gaps.json").items())]
