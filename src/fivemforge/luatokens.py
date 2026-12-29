"""Lua cut into words, numbers and texts, as FiveM's Lua reads them."""
from __future__ import annotations

import re

KEYWORDS = {"and", "break", "do", "else", "elseif", "end", "false", "for", "function", "goto", "if", "in", "local", "nil", "not",
            "or", "repeat", "return", "then", "true", "until", "while"}

_TOKEN = re.compile(r"""
    (?P<ws>[ \t\f\v\r]+) | (?P<nl>\n)
  | (?P<lcomment>--\[(?P<lc>=*)\[) | (?P<comment>--[^\n]*) | (?P<ccomment>/\*)
  | (?P<lstring>\[(?P<ls>=*)\[)
  | (?P<name>[A-Za-z_][A-Za-z0-9_]*)
  | (?P<num>0[xX][0-9a-fA-F]*\.?[0-9a-fA-F]*(?:[pP][+-]?[0-9]+)?|(?:[0-9]+\.?[0-9]*|\.[0-9]+)(?:[eE][+-]?[0-9]+)?)
  | (?P<quote>["'`])
  | (?P<op><<=|>>=|\.\.\.|\+=|-=|\*=|/=|&=|\|=|\^=|==|~=|<=|>=|//|<<|>>|::|\.\.|[-+*/%^\#&~|<>=(){}\[\];:,.?])
""", re.X)


class LuaSyntaxError(Exception):
    def __init__(self, line: int, message: str):
        super().__init__(f"line {line}: {message}")
        self.line, self.message = line, message


class Token:
    __slots__ = ("t", "v", "line", "a", "b")

    def __init__(self, t, v, line):
        self.t, self.v, self.line = t, v, line
        self.a = self.b = 0  # source[a:b], set by tokenize


_ESC = {"n": "\n", "t": "\t", "r": "\r", "a": "\a", "b": "\b", "f": "\f", "v": "\v", "\\": "\\", '"': '"', "'": "'", "`": "`", "\n": "\n"}


def _string(src: str, i: int, quote: str, line: int) -> tuple[str, int, int]:
    out, n, start = [], len(src), line
    while True:
        if i >= n:
            raise LuaSyntaxError(start, "unfinished string")
        c = src[i]
        if c == quote:
            return "".join(out), i + 1, line
        if c == "\n":
            raise LuaSyntaxError(line, "unfinished string")
        if c != "\\":
            j = i + 1
            while j < n and src[j] not in ('\\', "\n", quote):
                j += 1
            out.append(src[i:j])
            i = j
            continue
        i += 1
        e = src[i:i + 1]
        if e in _ESC and e:
            out.append(_ESC[e])
            line += e == "\n"
            i += 1
        elif e == "x":
            h = src[i + 1:i + 3]
            if not re.fullmatch(r"[0-9a-fA-F]{2}", h):
                raise LuaSyntaxError(line, "hexadecimal digit expected in \\x escape")
            out.append(chr(int(h, 16)))
            i += 3
        elif e == "z":
            i += 1
            while i < n and src[i] in " \t\r\n\f\v":
                line += src[i] == "\n"
                i += 1
        elif e == "u":
            m = re.match(r"\{([0-9a-fA-F]+)\}", src[i + 1:i + 14])
            if not m:
                raise LuaSyntaxError(line, "missing '{' in \\u{xxxx}")
            cp = int(m.group(1), 16)
            out.append(chr(cp) if cp < 0x110000 else "\ufffd")
            i += 1 + m.end()
        elif e.isdigit():
            m = re.match(r"[0-9]{1,3}", src[i:i + 3])
            if int(m.group()) > 255:
                raise LuaSyntaxError(line, "decimal escape too large")
            out.append(chr(int(m.group())))
            i += m.end()
        else:
            raise LuaSyntaxError(line, f"invalid escape sequence '\\{e}'")


def _number(text: str, line: int) -> Token:
    low = text.lower()
    if low.startswith("0x"):
        body = low[2:]
        if "." in body or "p" in body:
            try:
                return Token("float", float.fromhex(low), line)
            except ValueError:
                raise LuaSyntaxError(line, f"malformed number near '{text}'") from None
        if not body:
            raise LuaSyntaxError(line, f"malformed number near '{text}'")
        v = int(body, 16) & 0xFFFFFFFFFFFFFFFF
        return Token("int", v - (1 << 64) if v >> 63 else v, line)
    if "." in low or "e" in low:
        return Token("float", float(low), line)
    v = int(low)
    return Token("float", float(v), line) if v >= 1 << 63 else Token("int", v, line)


def tokenize(src: str) -> tuple[list[Token], list[tuple[int, str]]]:
    """(tokens ending with eof, [(line, comment text)])."""
    if src.startswith("\ufeff"):
        src = src[1:]
    toks, comments = [], []
    i, n, line = 0, len(src), 1
    match = _TOKEN.match
    while i < n:
        begin, had = i, len(toks)
        m = match(src, i)
        if not m:
            raise LuaSyntaxError(line, f"unexpected symbol near '{src[i]}'")
        kind, text = m.lastgroup, m.group()
        if kind == "lc":
            kind = "lcomment"
        elif kind == "ls":
            kind = "lstring"
        if kind == "ws":
            i = m.end()
        elif kind == "nl":
            line += 1
            i = m.end()
        elif kind == "name":
            toks.append(Token(text if text in KEYWORDS else "name", text, line))
            i = m.end()
        elif kind == "op":
            toks.append(Token(text, text, line))
            i = m.end()
        elif kind == "num":
            i = m.end()
            if i < n and (src[i].isalnum() or src[i] == "_"):
                raise LuaSyntaxError(line, f"malformed number near '{text + src[i]}'")
            toks.append(_number(text, line))
        elif kind == "quote":
            start = line
            value, i, line = _string(src, m.end(), text, line)
            toks.append(Token("hash" if text == "`" else "string", value, start))
        elif kind == "comment":
            comments.append((line, text[2:].strip()))
            i = m.end()
        elif kind == "ccomment":
            j = src.find("*/", m.end())
            if j < 0:
                raise LuaSyntaxError(line, "unfinished long comment")
            comments.append((line, src[m.end():j].strip()))
            line += src.count("\n", i, j)
            i = j + 2
        else:  # long string or long comment
            close = "]" + "=" * len(m.group("lc") if kind == "lcomment" else m.group("ls")) + "]"
            j = src.find(close, m.end())
            if j < 0:
                raise LuaSyntaxError(line, "unfinished long " + ("comment" if kind == "lcomment" else "string"))
            body = src[m.end():j]
            if kind == "lcomment":
                comments.append((line, body.strip()))
            else:
                toks.append(Token("string", body[1:] if body.startswith("\n") else body, line))
            line += body.count("\n")
            i = j + len(close)
        if len(toks) > had:
            toks[-1].a, toks[-1].b = begin, i
    toks.append(Token("eof", "<eof>", line))
    return toks, comments
