"""What an error text means: the rows of knowledge/errors that fit it, with what is special about this one line."""
from __future__ import annotations

import re

from . import guides
from .util import short

LONG = 20       # a general row that matches less than this says only that something is wrong: `crash`, `timed out`
_AT = re.compile(r"@?([\w\-\[\]]+)/([\w\-./]+\.(?:lua|js|ts|cs)):(\d+)")
_NIL = re.compile(r"attempt to call a nil value \(global '(\w+)'\)")


def _exact(pattern: str) -> int:
    """How many characters of a message the pattern spells out itself: groups, classes and wildcards do not count."""
    return len(re.sub(r"\(\?:[^()]*\)[*+?]?|\[[^\]]*\][*+?]?|\\[wdsbWDSB][*+?]?|\.[*+?]+|[\\()?*+|]", "", pattern))


def known(lines: list[str], numbered: bool = False, pasted: bool = False) -> list[dict]:
    """Rows of the error table that fit, each once with its count, its place, and what is special about this one. `pasted`: the text may also
    be a wish in somebody's own words; only what clearly is a message of a program counts."""
    found: dict[tuple, dict] = {}
    for n, line in enumerate(lines, 1):
        line = _plain(line)
        name, here = _nil_call(line)
        for i, row, m in fitting(line, pasted):
            mine = here if row.get("guide") == "natives#a-native-is-nil" else ""
            said = m.groups() if row.get("general") else ()     # a general row names what this line is about: other names, another answer
            f = found.get((i, mine and name, said))
            if not f:
                at = _AT.search(line)
                f = found[i, mine and name, said] = {
                    "text": short(line.strip(), 240),
                    "count": 0,
                    **({"line": n} if numbered else {}),
                    **({"at": f"{at[1]}/{at[2]}:{at[3]}"} if at else {}),
                    **{k: _named(row, row[k], m) for k in ("means", "fix", "where", "guide") if row.get(k)},
                    **({"here": mine} if mine else {}),
                    **(_reload(row["reload"]) if row.get("reload") else {}),
                }
            f["count"] += 1
    return list(found.values())


def fitting(line: str, pasted: bool = False) -> list[tuple[int, dict, re.Match]]:
    """The rows for one line: the exact ones, and only when there is none, the first general one of its family."""
    fits = [(i, row, m) for i, row in enumerate(guides.errors()) if not row.get("general") and (m := row["rx"].search(line))]
    if not fits:
        return next(([(i, row, m)] for i, row in enumerate(guides.errors()) if row.get("general") and (m := row["rx"].search(line))
                     and (not pasted or len(m[0]) >= LONG)), [])
    return [(i, row, m) for i, row, m in fits       # `AnimStore Pool Full` says more than `\w+ Pool Full`
            if not any(o.start() == m.start() and _exact(r["match"]) > _exact(row["match"]) for _, r, o in fits)]


def _plain(line: str) -> str:
    """The line as programs print it: who types it from memory leaves out quotes, or takes the ones of his keyboard."""
    line = re.sub("[\u2018\u2019\u00b4`]", "'", re.sub("[\u201c\u201d\u201e]", '"', line))
    return re.sub(r"\b(does|could|did|is|was|ca|do)nt\b", r"\1n't", line, flags=re.I)


def _named(row: dict, text: str, m: re.Match) -> str:
    """`{1}` in a general row is what the line says at that place."""
    return re.sub(r"\{(\d)\}", lambda x: short(m[int(x[1])] or "", 80) or "it", text) if row.get("general") else text


def _reload(what: str) -> dict:
    from . import reload
    return reload.note(what)


def _nil_call(line: str) -> tuple[str, str]:
    """For `attempt to call a nil value (global 'X')`: X, and why it is nil here."""
    m = _NIL.search(line)
    if not m:
        return "", ""
    from . import data, natives
    name = m[1]
    rows = natives.index()["by_lua"].get(name)
    if rows:
        sides = {s for r in rows for s in r["s"]}
        if any(r.get("e") for r in rows):
            return name, f"{name} exists only on FiveM for GTAV Enhanced"
        if len(sides) == 1:
            return name, f"{name} exists only on the {natives.SIDES[sides.pop()]}; this script runs on the other side"
        return name, f"{name} is a native on both sides: a variable of the same name hides it, or the server is older than the native"
    own = next((r for r in data.table("runtime-functions").rows if str(r[0]) == name), None)
    if own:
        return name, f"{name} is one of FiveM's own functions ({own[1]}); this script runs on the other side"
    near = natives.nearest(name, 3) if re.search(r"[a-z][A-Z]", name) else []
    return name, (f"nothing in FiveM is called {name}" + (f"; the nearest natives are {', '.join(near)}" if near else "")
                  + ". If it is yours, the file that defines it is not loaded before this one, or defines it as local")
