"""Which routes fit a request: the phrases of a route against the words that were asked for.

A score is about 0 to 1.4. It is made of the best phrase of the route, of how much of the request the route knows at all, of a phrase that the
request holds completely, however much else it says, and of what the route talks about most (TOPIC): chosen by asking for 1500 phrases of the
routes with the phrase itself taken out. Rare words weigh more than common ones; words nobody knows make every route less sure.
"""
from __future__ import annotations

import math
import re
from collections import Counter
from functools import lru_cache

from .. import guides
from ..prepared import prepared
from . import cards
from .reading import SOURCES, english, fold, is_fix, plain, split, tokens, understand, verb

SURE = 0.50     # a route below this is a guess
FIXES = 0.3     # what a request to repair adds to a route that is all about repairs
WHOLE = 0.16    # what a phrase adds that the request holds completely
TOPIC = 0.5     # what it adds that the request is about the words the route uses most
COMMON = 4.0    # no word counts for more than this in a topic
NOT_THIS = 0.3  # what a word costs that a card says leads elsewhere
# Which job a request is about says little about the kind of work it asks for.
OCCUPATIONS = {"police", "ambulance", "mechanic", "taxi", "farmer"}
# What follows only describes the thing in front: `a robbery with a minigame`.
DETAIL = re.compile(r"\b(?:with|that|which|where|when|whenever|while|if|because|so|like)\b", re.I)
READ_ONLY_ROUTES = frozenset({
    "survey", "change-impact", "framework-call", "find-native", "find-data",
    "find-hash", "read-error", "ped-who", "server-catalog", "map-refs-atlas",
    "game-names", "ui-look", "ways-in", "audit-download",
})


@lru_cache(maxsize=1)
def routes() -> tuple[list[dict], dict[str, float]]:
    """(routes with their phrases as word sets, weight per word)."""
    rows, weight = prepared("route-rows", [*SOURCES, guides.INTENTS, cards.FOLDER / "cards"], _routes)
    return [{**r, "it": it} for r, it in zip(rows, cards.wishes(), strict=True)], weight


def _routes() -> tuple[list[dict], dict[str, float]]:
    rows = []
    for it in cards.wishes():
        card = cards.cards()[it["id"]]
        said = [plain(p)[0] for p in (it["title"], *it["match"], *card["also"])]
        phrases = [(p, v, w) for p, v, w in ((frozenset(tokens(s)), verb(s), frozenset(split(s))) for s in said) if p]
        verbs = Counter(v for _, v, _ in phrases if v)
        often = verbs.most_common(1)
        rows.append({"phrases": phrases, "words": frozenset().union(*(p for p, _, _ in phrases)), "fix": sum(map(is_fix, said[1:])) / max(1, len(said) - 1),
                     "verb": often[0][0] if often and often[0][1] >= 0.4 * verbs.total() else None, "not": frozenset(fold(w) for w in card["not"])})
    seen = Counter(w for r in rows for w in r["words"])
    weight = {w: min(2.0 if w in OCCUPATIONS else 9.0, 1 + math.log((len(rows) + 1) / n)) for w, n in seen.items()}
    for r in rows:
        often = Counter(w for p, _, _ in r["phrases"] for w in p)
        topic = {w: min(COMMON, weight[w]) * math.sqrt(n / len(r["phrases"])) for w, n in often.items()}
        size = math.sqrt(sum(n * n for n in topic.values()))
        r["topic"] = {w: n / size for w, n in topic.items()}
    return rows, weight


@lru_cache(maxsize=1)
def vocabulary() -> dict[str, str]:
    """Every spelling that may be meant by a typo -> its folded word."""
    return prepared("vocabulary", [*SOURCES, guides.INTENTS, cards.FOLDER / "cards"], _spellings)


def _spellings() -> dict[str, str]:
    e = english()
    out = {w: idea for w, idea in e["same"].items() if len(w) > 3}
    said = (plain(p)[0] for it in cards.wishes() for p in (it["title"], *it["match"], *cards.cards()[it["id"]]["also"]))
    return out | {w: fold(w) for s in said for w in split(s) if len(w) > 3 and w not in e["filler"]}


@lru_cache(maxsize=256)
def meant(text: str) -> dict:
    """`understand` with the words the routes know."""
    return understand(text, routes()[1], vocabulary())


def _phrase(r: dict, want: set[str], words: set[str], act: str | None, weight: dict[str, float], total: float) -> float:
    """How well the best phrase of a route fits."""
    best = 0.0
    for p, does, said in r["phrases"]:
        if want.isdisjoint(p):
            continue
        hit = sum(weight[w] for w in want & p)
        size = sum(weight[w] for w in p)
        score = (2 * hit / (size + total) * 0.55 + hit / total * 0.45 + (0.06 if act and act == does else 0)
                 + 0.06 * len(words & said) / len(words | said))     # the words as they were written settle a tie
        if len(p) > 1 and p <= want:
            score += WHOLE * min(1.0, size / 9)
        best = max(best, 1.5 if words == said else score)     # a phrase of the route, word for word
    return best


def _topic(want: set[str], weight: dict[str, float]) -> dict[str, float]:
    """The request as a direction in the space of words, as `topic` of a route is one."""
    out = {w: min(COMMON, weight[w]) for w in want}
    size = math.sqrt(sum(n * n for n in out.values()))
    return {w: n / size for w, n in out.items()}


def _lean(r: dict, u: dict, act: str | None) -> float:
    """What the kind of request says about a route: to repair, to look up, to make."""
    out = FIXES * r["fix"] - 0.1 if u["fix"] else -0.12 * r["fix"]
    if r["it"].get("lookup"):
        out += 0.12 if u["ask"] else -0.12
    if act in ("read", "change") and r["verb"] == "make":
        out -= 0.08
    if u["ask"] and u["framework"] and r["it"]["id"] == "framework-call":
        out += 0.10
    return out - (NOT_THIS if r["not"] & set(u["words"]) else 0)


@lru_cache(maxsize=128)
def score(text: str) -> tuple[list[tuple[float, dict]], dict]:
    """Routes by score, best first, for the request as one piece."""
    rows, weight = routes()
    u, said = meant(text), plain(text)[0]
    want = set(u["words"])
    main = set(meant(DETAIL.split(said)[0])["words"])
    weight = {w: weight[w] * 0.6 if main and w not in main else weight[w] for w in want} | {w: n for w, n in weight.items() if w not in want}
    total = sum(weight[w] for w in want)
    if not total:
        return [], u
    sure = total / (total + 1.6 * min(4, len(u["unknown"])))
    out, act, words, topic = [], verb(said), set(split(said)), _topic(want, weight)
    for r in rows:
        if best := _phrase(r, want, words, act, weight, total):
            covered = sum(weight[w] for w in want & r["words"]) / total
            about = sum(n * r["topic"].get(w, 0) for w, n in topic.items())
            out.append(((0.6 * best + 0.4 * covered + TOPIC * about) / (1 + TOPIC * 0.6) * sure + _lean(r, u, act), r["it"]))
    out.sort(key=lambda x: (-x[0], x[1]["id"]))
    return out, u


def known_part(route: str, u: dict) -> tuple[float, float]:
    """How much of a request a route knows at all, and how much its best phrase does (0 to 1)."""
    rows, weight = routes()
    r, want = next(r for r in rows if r["it"]["id"] == route), set(u["words"])
    total = sum(weight[w] for w in want) or 1
    return sum(weight[w] for w in want & r["words"]) / total, max((sum(weight[w] for w in want & p) / total for p, _, _ in r["phrases"]), default=0)
