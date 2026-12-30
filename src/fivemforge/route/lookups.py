"""Lookup commands a request answers by itself: a native it names, a table it asks about."""
from __future__ import annotations

import re

from .. import data, natives
from .jobs import parts
from .ranking import meant
from .reading import ASK, FRAMEWORKS, HASH, MAKE, english, fold, plain, split

NAMED = re.compile(r"\b(?:[A-Z][a-z0-9]+(?:[A-Z][A-Za-z0-9_]*)|N_0x\w+|0x[0-9A-Fa-f]{6,}|[A-Z]+(?:_[A-Z0-9]+)+)\b")


def lookups(text: str) -> list[str]:
    out = []
    for w in dict.fromkeys(NAMED.findall(text)):
        rows, _ = natives.find(w)
        if rows:
            out.append(f"fivemforge native {rows[0]['l']}")
        elif w.startswith("0x") and len(w) <= 10:
            out.append(f"fivemforge data hash {w}")
    out += [f"fivemforge data hash {h}" for h in HASH.findall(text) if not any(h in o for o in out)]
    out += filter(None, (_table(part) for part in parts(text) or [text]))
    return list(dict.fromkeys(out))[:3]


def _table(part: str) -> str:
    """`fivemforge data <table> <words>` when a piece asks for something a table holds."""
    fixed, filler = meant(part)["corrected"], english()["filler"]
    words = [fixed.get(w, w) for w in split(plain(part)[0])]
    spare = filler | ASK | MAKE | FRAMEWORKS.keys() | {"spawn", "server", "map", "model", "models", "called"}
    if len(words) > 3 and not ASK & set(words):
        return ""
    for n, i in [(size, at) for size in (2, 1) for at in range(len(words) - size + 1)]:
        pair = words[i:i + n]
        table = None if all(w in filler or w in ASK and n == 1 for w in pair) else data.known("-".join(pair))
        if table:
            kind = [fold(pair[0])] if table == "places" and n == 1 else []
            rest = [w for j, w in enumerate(words) if not i <= j < i + n and w not in spare]
            return " ".join(["fivemforge data", table, *kind, *rest[:3]])
    return ""
