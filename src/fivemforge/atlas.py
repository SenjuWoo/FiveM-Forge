"""The map of what can be made for FiveM: every term with what it is, how it is done, what is easy, what costs money, which commands come first.

    atlas.find("what is a ytyp")      # [entry, ...], the one that is meant first
    atlas.parts("a bakery where ...")  # the entries an idea is made of

`knowledge/atlas/<group>.json` holds the entries, `trees.json` the questions that lead to them. Words are English, German and Spanish as
beginners write them. A command an entry names and this forge does not have is left out of the answer.
"""
from __future__ import annotations

import difflib
import re
from functools import lru_cache

from . import data, guides, registry
from .finder import plain
from .util import KNOWLEDGE, TEMPLATES, load_json

FOLDER = KNOWLEDGE / "atlas"


def _stem(word: str) -> str:
    """door, doors; house, houses; Tür, Türen. Only plurals: `building` and `build` are not the same wish."""
    return re.sub(r"(?<=[a-z]{3})(?:es|s|en|e)$", "", word)


# What people put around the word they mean.
ASK = set(map(_stem, ("what is are was does do the a an of for in my i want to make build create add have need how can you me explain mean means meaning with and that where on it one some own "
          "tell about please know understand word fivem gta server players player should shall "
          "ein eine einen einem der die das den dem ist sind was wie wo mache macht machen baue bauen erstelle erstellen ich will mochte brauche fur mit und meinen mein mir eigene eigenen eigener bedeutet heisst "
          "un una el la los las de que es quiero hacer crear como mi con para y significa necesito").split()))
BOTH = set(map(_stem, ("difference", "unterschied", "diferencia", "versus", "vs")))


@lru_cache(None)
def groups() -> dict[str, dict]:
    """{id: {"title", "about", "entries": [...]}} in the order a beginner meets them."""
    order = ["design", "server", "code", "files", "maps", "vehicles", "people", "sound", "work"]
    return {g: load_json(FOLDER / f"{g}.json") for g in order}


@lru_cache(None)
def entries() -> dict[str, dict]:
    return {e["id"]: {**e, "group": g} for g, part in groups().items() for e in part["entries"]}


def trees() -> list[dict]:
    return load_json(FOLDER / "trees.json")["trees"]


def pictures() -> list[dict]:
    return load_json(FOLDER / "trees.json")["pictures"]


def _stems(text: str) -> tuple[str, ...]:
    return tuple(_stem(re.sub("(?<=[aou])e", "", w)) for w in plain(text).split())     # Tueren is Türen


@lru_cache(None)
def _phrases() -> dict[tuple[str, ...], str]:
    """Every way of saying an entry -> its id; the term itself wins over a synonym of another."""
    out = {}
    for ways in (lambda e: re.split(r"[:,(]| and ", e["term"]), lambda e: e["words"], lambda e: [e["id"], e["term"]]):      # the later ones win
        for e in entries().values():
            out.update({words: e["id"] for phrase in ways(e) if (words := _stems(phrase))})
    return out


def _found(text: str) -> list[tuple[int, int, str]]:
    """(where it begins, how many words, entry) of the longest phrases, without overlaps."""
    words, known, out, i = _stems(text), _phrases(), [], 0
    longest, ask = max(map(len, known)), ASK - {"server", "player"} if BOTH & set(words) else ASK
    while i < len(words):
        n = next((n for n in range(min(longest, len(words) - i), 0, -1) if words[i:i + n] in known and (n > 1 or words[i] not in ask or len(words) == 1)), 0)
        if n:
            out.append((i, n, known[words[i:i + n]]))
        i += n or 1
    return out


def find(text: str) -> list[dict]:
    """Entries for a word or question, the one that is meant first; empty when no entry has the words."""
    said = _stems(text)
    whole = _phrases().get(said) or _phrases().get(tuple(w for w in said if w not in ASK))
    ids = [whole] if whole else []
    ids += [e for _, _, e in sorted(_found(text), key=lambda f: -f[1])]
    asked = {w for w in said if w not in ASK and len(w) > 2}
    if asked and not ids:
        score = {}
        for e in entries().values():
            names, rest = set(_stems(" ".join([e["term"], *e["words"]]))), set(_stems(" ".join([e["plain"], e["how"], e["example"]])))
            points = sum(1.0 if w in names else 0.4 if w in rest else 0 for w in asked) / len(asked)
            if points > 0.5:
                score[e["id"]] = points
        ids = sorted(score, key=lambda i: -score[i])[:4]
    return [entries()[i] for i in dict.fromkeys(ids)]


def exact(text: str) -> bool:
    """Whether the whole text, without the words around it, is one way of saying an entry."""
    said = _stems(text)
    return said in _phrases() or tuple(w for w in said if w not in ASK) in _phrases()


def parts(text: str) -> list[dict]:
    """What an idea consists of, in the order it was said."""
    return [entries()[i] for i in dict.fromkeys(e for _, _, e in _found(text))]


def near(text: str, n: int = 3) -> list[str]:
    """Terms that look like the word: the way on when nothing fits."""
    names = {" ".join(p): i for p, i in _phrases().items()}
    out = []
    for word in [" ".join(_stems(text)), *(w for w in _stems(text) if w not in ASK)]:
        out += [entries()[names[m]]["term"] for m in difflib.get_close_matches(word, names, n, 0.82 if " " in plain(text) else 0.74)]
    return list(dict.fromkeys(out))[:n]


def tree(text: str) -> dict | None:
    """The question by its id, or the one that holds the words."""
    words = set(_stems(text)) - ASK
    return next((t for t in trees() if t["id"] == plain(text) or _stems(t["question"]) == _stems(text)), None) or next((t for t in trees() if words and words == set(_stems(t["question"])) - ASK), None)


def here(line: str) -> bool:
    """Whether this forge has the command, its action, the template, guide or table a line names."""
    registry.load()
    name, *rest = line.split()
    c = registry.COMMANDS.get(name)
    if not c or not rest or rest[0].startswith(("<", '"')):
        return bool(c)
    if name == "new":
        return (TEMPLATES / rest[0]).is_dir() or bool(c.args[0].options.get("choices") and rest[0] in c.args[0].options["choices"])
    if name == "guide":
        return rest[0].split("#")[0] in guides.guides()
    if name == "data":
        return rest[0] in ("hash", "enums") or bool(data.known(rest[0]))
    actions = c.args[0].options.get("choices") if c.args else None
    return not actions or rest[0] in actions


def runs(lines: list[str]) -> list[str]:
    return [f"fivemforge {x}" for x in lines if here(x)]
