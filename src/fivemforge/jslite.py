"""Just enough JavaScript, TypeScript and C# reading for the rules: comments and strings, not a parser.

strip_comments(src)   same length and lines, comments blanked, strings kept
strip(src)            comments and the contents of strings blanked, so brackets and keywords can be matched
closing(code, i)      index of the bracket that closes the one at i, in text from strip()
line_of(src, i)       1-based line
"""
from __future__ import annotations

import re

_TOKEN = re.compile(r"""//[^\n]*|/\*.*?\*/|"(?:\\.|[^"\\\n])*"|'(?:\\.|[^'\\\n])*'|`(?:\\.|[^`\\])*`|(?<=[=(,:\[!&|?{};\n])\s*/(?![/*\s])(?:\\.|\[(?:\\.|[^\]\\\n])*\]|[^/\\\n\[])+/[a-z]*""", re.S)
_PAIRS = {"(": ")", "[": "]", "{": "}"}


def _blank(text: str) -> str:
    return re.sub(r"[^\n]", " ", text)


def strip_comments(src: str) -> str:
    return _TOKEN.sub(lambda m: _blank(m[0]) if m[0].startswith(("//", "/*")) else m[0], src)


def strip(src: str) -> str:
    def one(m):
        t = m[0]
        if t.startswith(("//", "/*")):
            return _blank(t)
        if t[0] in "\"'`":
            return t[0] + _blank(t[1:-1]) + t[-1]
        return _blank(t)
    return _TOKEN.sub(one, src)


def closing(code: str, i: int) -> int:
    """len(code) when nothing closes it."""
    want = [_PAIRS[code[i]]]
    for j in range(i + 1, len(code)):
        c = code[j]
        if c in _PAIRS:
            want.append(_PAIRS[c])
        elif c in ")]}":
            if c != want.pop():
                return len(code)
            if not want:
                return j
    return len(code)


def line_of(src: str, i: int) -> int:
    return src.count("\n", 0, i) + 1
