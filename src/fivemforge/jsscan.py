"""JavaScript cut into words and brackets: what a regular expression, a text and an expression is."""
from __future__ import annotations

import re

_TOKEN = re.compile(
    r"""(?P<ws>\s+)|(?P<com>//[^\n]*|/\*.*?(?:\*/|\Z)|<!--|-->)|(?P<str>"(?:\\.|[^"\\\n])*"|'(?:\\.|[^'\\\n])*')
|(?P<num>(?:\d|\.\d)[\w.]*)|(?P<name>[A-Za-z_$#][\w$]*)|(?P<tpl>`)
|(?P<op>=>|\?\.(?!\d)|\?\?=?|&&=?|\|\|=?|\+\+|--|\*\*=?|[=!]==?|<<=?|>>>?=?|[<>]=|[+\-*/%&|^]=|\.\.\.|.)""",
    re.X | re.S,
)
_REGEX = re.compile(r"/(?![/*])(?:\\.|\[(?:\\.|[^\]\\\n])*\]|[^/\\\n\[])+/[a-z]*")
_OPEN = {"(": ")", "[": "]", "{": "}"}
_WORDS_BEFORE_REGEX = {"return", "typeof", "case", "in", "of", "delete", "void", "new", "do", "else", "await"}


class Node:
    """A token, or a bracket or template with what is inside."""

    __slots__ = ("k", "v", "a", "b", "nl", "kids")

    def __init__(self, k, v, a, b, nl=False, kids=()):
        self.k, self.v, self.a, self.b, self.nl, self.kids = k, v, a, b, nl, kids


def _scan(text: str, i: int, end: int, close: str = "", wrong: list | None = None) -> tuple[list, int]:
    """(nodes, position behind the closing bracket). `wrong` gets (position, bracket or quote, what was expected) for what does not pair up."""
    begin = i - 1
    out, nl = [], False
    while i < end:
        m = _TOKEN.match(text, i, end)
        kind, a, i = m.lastgroup, i, m.end()
        if kind in ("ws", "com"):
            nl = nl or "\n" in m[0]
            continue
        v = m[0]
        if kind == "tpl":
            kids = []
            while i < end and text[i] != "`":
                if text[i] == "\\":
                    i += 2
                elif text.startswith("${", i):
                    inner, i = _scan(text, i + 2, end, "}", wrong)
                    kids.append(inner)
                else:
                    i += 1
            i = min(i + 1, end)
            out.append(Node("tpl", "`", a, i, nl, kids))
        elif kind == "op" and v in _OPEN:
            kids, i = _scan(text, i, end, _OPEN[v], wrong)
            out.append(Node(v, v, a, i, nl, kids))
        elif kind == "op" and v in ")]}":
            if v == close:
                return out, i
            if wrong is not None:
                wrong.append((a, v, close))
            continue
        elif (
            kind == "op"
            and v in ("/", "/=")
            and (not out or out[-1].k == "op" and out[-1].v not in ("++", "--") or out[-1].v in _WORDS_BEFORE_REGEX or out[-1].k == "{")
            and (r := _REGEX.match(text, a, end))
        ):
            i = r.end()
            out.append(Node("re", r[0], a, i, nl))
        else:
            if v in ("'", '"') and wrong is not None:
                wrong.append((a, v, v))
            out.append(Node(kind, v, a, i, nl))
        nl = False
    if close and wrong is not None:
        wrong.append((begin, "", close))
    return out, i


def broken(text: str, a: int, b: int) -> tuple[int, str, str] | None:
    """The first bracket or quote of a script that has no partner: (position, what stands there, what was expected).
    An empty second part means the end of the script, and the position is then the bracket that stays open."""
    wrong: list[tuple[int, str, str]] = []
    _scan(text, a, b, wrong=wrong)
    return min(wrong, key=lambda w: (not w[1], w[0])) if wrong else None


_GOES_ON = {
    ".",
    "?.",
    "?",
    ":",
    "+",
    "-",
    "*",
    "/",
    "%",
    "&&",
    "||",
    "??",
    "===",
    "!==",
    "==",
    "!=",
    "<",
    ">",
    "<=",
    ">=",
    "=",
    "=>",
    "&",
    "|",
    "^",
    ",",
    "**",
}


def _expression(nodes: list, i: int, commas: bool = False) -> list:
    """The nodes of the expression that starts at index i, up to `;`, a comma or a line end that ends the statement."""
    out = []
    for n in nodes[i:]:
        if n.k == "op" and (n.v == ";" or n.v == "," and not commas):
            break
        if (
            n.nl
            and out
            and not (n.k in ("(", "[", "tpl") or n.k == "op" and n.v in _GOES_ON)
            and not (out[-1].k == "op" and out[-1].v in _GOES_ON | {"!", "~", "..."})
            and out[-1].v not in ("return", "new", "await", "typeof")
        ):
            break
        out.append(n)
    return out


def _split(nodes: list, *ops: str) -> list[list]:
    out = [[]]
    for n in nodes:
        if n.k == "op" and n.v in ops:
            out.append([])
        else:
            out[-1].append(n)
    return out


def _step(bracket: Node) -> int | str:
    """The way [0], ['name'] or [i] takes; "*" for any."""
    key = bracket.kids[0] if len(bracket.kids) == 1 else None
    return int(key.v) if key and key.k == "num" and key.v.isdigit() else key.v[1:-1] if key and key.k == "str" else "*"
