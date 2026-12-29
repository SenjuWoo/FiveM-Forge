"""Which values a page writes into its HTML without making them safe first.

    page = Page({"app.js": text, "util.js": text})      # all scripts of a page that a person wrote; .html files give their <script> blocks
    page.raw("app.js", at)                              # [(source of the part, file, position)] for the expression that starts at this character

A part is safe when it is written in the page itself, is a number, or went through an escaper. An escaper is known by what it does (it replaces at
least & and < with entities, or goes through textContent), whatever it is called and in whichever file it stands. Values are followed through
variables, functions of the page, `.map(...).join('')`, ternaries, objects and lists the page writes itself; what comes from a message stays open.
"""

from __future__ import annotations

import re
from bisect import bisect_right
from dataclasses import dataclass, field

_TOKEN = re.compile(
    r"""(?P<ws>\s+)|(?P<com>//[^\n]*|/\*.*?(?:\*/|\Z)|<!--|-->)|(?P<str>"(?:\\.|[^"\\\n])*"|'(?:\\.|[^'\\\n])*')
|(?P<num>(?:\d|\.\d)[\w.]*)|(?P<name>[A-Za-z_$#][\w$]*)|(?P<tpl>`)
|(?P<op>=>|\?\.(?!\d)|\?\?=?|&&=?|\|\|=?|\+\+|--|\*\*=?|[=!]==?|<<=?|>>>?=?|[<>]=|[+\-*/%&|^]=|\.\.\.|.)""",
    re.X | re.S,
)
_REGEX = re.compile(r"/(?![/*])(?:\\.|\[(?:\\.|[^\]\\\n])*\]|[^/\\\n\[])+/[a-z]*")
_OPEN = {"(": ")", "[": "]", "{": "}"}
_WORDS_BEFORE_REGEX = {"return", "typeof", "case", "in", "of", "delete", "void", "new", "do", "else", "await"}
_COMPARES = {"===", "!==", "==", "!=", "<", ">", "<=", ">=", "|", "&", "^", "<<", ">>", ">>>"}
_NO_CALL = {"if", "for", "while", "switch", "catch", "return", "typeof", "await", "function", "with"}
CONSTANT = {"true", "false", "null", "undefined", "NaN", "Infinity"}
NUMBER = re.compile(  # names that say what they hold: nobody types a text into a count
    r"(?:\w*(?:[Cc]ount|[Aa]mount|[Pp]rice|[Cc]ost|[Tt]otal|[Ll]evel|[Pp]ercent|[Pp]ct|[Pp]rogress|[Ww]idth|[Hh]eight|[Ll]ength|[Ii]ndex"
    r"|[Dd]uration|[Ss]econds|[Mm]inutes"
    r"|[Hh]ours|[Qq]uantity|[Dd]istance|[Ss]peed|[Oo]ffset(?:Top|Left)?|Id)|(?:max|min)[A-Z]\w*|size|idx|id|i|j|k|n|x|y|z|max|min|qty|xp"
    r"|lvl|left|top|right|bottom|num|ms|_id)$"
)
TEXT = re.compile(  # and names that hold what somebody typed or chose
    r"(?i)(^|.*[\W_a-z])(name|label|title|text|msg|message|note|reason|desc|description|body|subject|comment|content|author|sender"
    r"|nick(name)?|plate|address|bio|motto|reply"
    r"|headline|caption|answer|question|topic|html|input|url|image|img|avatar|photo|picture|link|street)$"
)
MARKUP = re.compile(r"(?i)\w*(html|markup|body|content)$")  # names that hold HTML the page has put together somewhere else
ESCAPES = re.compile(r"escape|saniti[sz]e|purify|encode", re.I)
TRANSLATES = re.compile(r"(t|L|_|__|_U|tr|i18n|lang|locales?|translate|translations?|strings)$", re.I)  # texts of the resource itself
NUMERIC_CALLS = {
    "Number",
    "parseInt",
    "parseFloat",
    "Boolean",
    "BigInt",
    "isNaN",
    "Array",
    "Set",
    "requestAnimationFrame",
    "setTimeout",
    "setInterval",
}
NUMERIC_METHODS = re.compile(
    r"to(Fixed|Precision|Exponential|LocaleString|LocaleTimeString|LocaleDateString|ISOString|TimeString|DateString|UTCString)$|get(Time"
    r"|FullYear|Month|Date|Day|Hours|Minutes"
    r"|Seconds|Milliseconds|BoundingClientRect)$|(findI|i|lastI)ndexOf$|findIndex$|charCodeAt$|codePointAt$|includes$|startsWith$|endsWith$"
    r"|some$|every$|test$|now$|format$|has$"
)
KEEPS = {
    "trim",
    "trimStart",
    "trimEnd",
    "toUpperCase",
    "toLowerCase",
    "slice",
    "substring",
    "substr",
    "charAt",
    "at",
    "normalize",
    "split",
    "filter",
    "sort",
    "reverse",
    "flat",
    "find",
    "pop",
    "shift",
    "splice",
    "toString",
    "valueOf",
    "values",
    "keys",
    "entries",
    "toSorted",
    "toReversed",
    "get",
    "assign",
    "freeze",
    "from",
}


class Node:
    """A token, or a bracket or template with what is inside."""

    __slots__ = ("k", "v", "a", "b", "nl", "kids")

    def __init__(self, k, v, a, b, nl=False, kids=()):
        self.k, self.v, self.a, self.b, self.nl, self.kids = k, v, a, b, nl, kids


@dataclass
class Fn:
    name: str
    params: list[dict[str, tuple]]  # per parameter {name: way into the argument}, see _binds
    body: list
    block: bool
    a: int
    b: int
    escapes: bool = False
    up: Fn | None = None
    own: set = field(default_factory=set)


@dataclass
class Value:
    """Something a name gets: "is" (assigned, or the part `way` of it), "put" (added to a list) or "set" (written behind the key way[0])."""

    name: str
    nodes: list
    at: int
    kind: str
    way: tuple = ()


@dataclass
class Script:
    rel: str
    text: str
    at: dict = field(default_factory=dict)  # position -> (list, index)
    calls: dict = field(default_factory=dict)  # name -> [(list, index of the bracket)]
    first: dict = field(default_factory=dict)  # position of a first argument -> (list, index of the bracket)
    fns: list[Fn] = field(default_factory=list)
    begins: list[int] = field(default_factory=list)
    starts: dict = field(default_factory=dict)  # position -> function
    values: list[Value] = field(default_factory=list)
    keys: dict = field(default_factory=dict)  # html, body, ... -> [nodes] written behind such a key or into such a property
    declared: list = field(default_factory=list)  # (name, position)
    bare: set = field(default_factory=set)  # names that stand somewhere without being called

    def around(self, at: int) -> Fn | None:
        i = bisect_right(self.begins, at)
        f = self.fns[i - 1] if i else None
        while f is not None and at >= f.b:
            f = f.up
        return f

    def scope(self, name: str, at: int) -> Fn | None:
        """The function a name belongs to at this place, None for the whole page."""
        f = self.around(at)
        while f is not None and name not in f.own:
            f = f.up
        return f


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


def _binds(part: list, way: tuple = ()) -> dict[str, tuple]:
    """Names a parameter or a pattern binds, each with the way to it: { a, b: [c] } gives {"a": ("a",), "c": ("b", 0)}."""
    first = part[0] if part else None
    if first is None or first.k == "name":
        return {first.v: way} if first and (len(part) == 1 or part[1].v == "=") else {}
    out = {}
    for i, x in enumerate(_split(first.kids, ",") if first.k in ("{", "[") else ()):
        if x and x[0].v == "...":
            out.update(_binds(x[1:], way))
        elif first.k == "[":
            out.update(_binds(x, (*way, i)))
        elif x:
            out.update(_binds(x[2:] if len(x) > 2 and x[1].v == ":" else x, (*way, x[0].v.strip("'\""))))
    return out


def _start(nodes: list, j: int) -> int:
    """Where the chain that ends at index j begins: a in a.b(c)[d]."""
    while j > 0 and (nodes[j].k in ("(", "[") or nodes[j].v in (".", "?.") or nodes[j - 1].v in (".", "?.")):
        j -= 1
    return j


def _step(bracket: Node) -> int | str:
    """The way [0], ['name'] or [i] takes; "*" for any."""
    key = bracket.kids[0] if len(bracket.kids) == 1 else None
    return int(key.v) if key and key.k == "num" and key.v.isdigit() else key.v[1:-1] if key and key.k == "str" else "*"


def _ways(nodes: list) -> list[list]:
    """What an expression can be: both sides of ? :, all of || and ??, the last of && and of an assignment."""
    ops = {n.v for n in nodes if n.k == "op"}
    for sign in ("=", "+="):
        if sign in ops:
            return _ways(_split(nodes, sign)[-1])
    if "?" in ops:
        at, depth = next(i for i, n in enumerate(nodes) if n.k == "op" and n.v == "?"), 0
        for j in range(at + 1, len(nodes)):
            if nodes[j].k == "op" and nodes[j].v in ("?", ":"):
                if nodes[j].v == ":" and depth == 0:
                    return _ways(nodes[at + 1 : j]) + _ways(nodes[j + 1 :])
                depth += 1 if nodes[j].v == "?" else -1
        return []
    if ops & {"||", "??"}:
        return [way for part in _split(nodes, "||", "??") for way in _ways(part)]
    return _ways(_split(nodes, "&&")[-1]) if "&&" in ops else [nodes]


def _is_text(part: str) -> bool:
    return bool(TEXT.match(part)) and not NUMBER.match(part.rsplit(".", 1)[-1])


class Page:
    def __init__(self, texts: dict[str, str], sent: set[str] | None = None):
        """sent: every word of the client scripts, when they are known; a key that stands nowhere in them never arrives in a message."""
        self.sent = sent
        self.scripts: dict[str, Script] = {}
        for rel, text in texts.items():
            s = self.scripts[rel] = Script(rel, text)
            blocks = (
                [(m.start(1), m.end(1)) for m in re.finditer(r"<script\b[^>]*>(.*?)</script\b[^>]*>", text, re.S | re.I)]
                if rel.endswith((".html", ".htm"))
                else [(0, len(text))]
            )
            for a, b in blocks:
                self._walk(s, _scan(text, a, b)[0])
        whole = "\n".join(texts.values())
        entities = "&amp;" in whole and "&lt;" in whole
        self._done: dict[tuple, list | None] = {}
        self._sources: dict[tuple, list] = {}
        self._named: dict[str, list] = {}
        self._values: dict[tuple, list] = {}  # (file, function it belongs to, name) -> [Value]
        for s in self.scripts.values():
            for f in s.fns:
                f.escapes = self._escapes(s.text[f.a : f.b], entities)
                self._named.setdefault(f.name, []).append((s, f))
            self._nest(s)

    @staticmethod
    def _escapes(code: str, entities: bool) -> bool:
        if len(code) > 1500:
            return False
        both = re.search(r"replace(All)?\(\s*(/&/|['\"]&['\"])", code) and re.search(r"replace(All)?\(\s*(/</|['\"]<['\"])", code)
        group = re.search(r"replace(All)?\(\s*/\[(?=[^\]]*&)(?=[^\]]*<)[^\]]*\]/", code)
        text = re.search(r"\.(textContent|innerText)\s*=|createTextNode\(|\.text\(\s*\w", code) and re.search(
            r"return[^;]*(\.innerHTML|\.html\(\))|=>[^;{]*(\.innerHTML|\.html\(\))", code
        )
        return bool(both and "&lt;" in code or group and (entities or "&#" in code) or text)

    # ---- reading: functions, assignments ---------------------------------------------------------------------------------

    def _walk(self, s: Script, nodes: list) -> None:
        for i, n in enumerate(nodes):
            s.at[n.a] = (nodes, i)
            before, after = nodes[i - 1] if i else None, nodes[i + 1] if i + 1 < len(nodes) else None
            if n.k == "(" and before and before.k == "name" and not (after and after.k == "{") and not (i > 1 and nodes[i - 2].v == "function"):
                s.calls.setdefault(before.v, []).append((nodes, i))
                if n.kids:
                    s.first[n.kids[0].a] = (nodes, i)
            if n.k == "name" and n.v == "function":
                j = i + 1 + (after is not None and after.v == "*")
                name = nodes[j].v if j < len(nodes) and nodes[j].k == "name" else self._title(nodes, i)
                j += j < len(nodes) and nodes[j].k == "name"
                if j + 1 < len(nodes) and nodes[j].k == "(" and nodes[j + 1].k == "{":
                    self._function(s, nodes, i, name, nodes[j].kids, nodes[j + 1].kids, True, nodes[j + 1].b)
            elif n.k == "op" and n.v == "=>" and before and after:
                params = before.kids if before.k == "(" else [before]
                start = i - 1 - (i > 1 and nodes[i - 2].v == "async")
                body = [after] if after.k == "{" else _expression(nodes, i + 1)
                self._function(
                    s,
                    nodes,
                    start,
                    self._title(nodes, start),
                    params,
                    after.kids if after.k == "{" else body,
                    after.k == "{",
                    (body or [after])[-1].b,
                )
            elif (
                n.k == "name"
                and after is not None
                and after.k == "("
                and i + 2 < len(nodes)
                and nodes[i + 2].k == "{"
                and n.v not in _NO_CALL
                and not (before and (before.v in ("function", ".", "new") or before.k == "op" and before.v not in (",", ";")))
            ):
                self._function(s, nodes, i, n.v, after.kids, nodes[i + 2].kids, True, nodes[i + 2].b)
            elif n.k == "op" and n.v in ("=", "+=", "??=", "||=") and before:
                self._assigned(s, nodes, i, before)
            elif n.k == "op" and n.v == ":" and before and MARKUP.match(before.v) and (i == 1 or nodes[i - 2].v == ","):
                s.keys.setdefault(before.v, []).append(_expression(nodes, i + 1))
            elif n.k == "name" and n.v in ("of", "in") and before and i > 1 and nodes[i - 2].v in ("const", "let", "var"):
                for x, way in _binds([before], ("*",)).items():
                    s.values.append(Value(x, nodes[i + 1 :], n.a, "is", way))
                    s.declared.append((x, before.a))
            elif (
                n.k == "name"
                and n.v in ("push", "unshift", "add", "set", "append", "assign")
                and before
                and before.v in (".", "?.")
                and after is not None
                and after.k == "("
            ):
                base = nodes[i - 2] if i > 1 else None
                if n.v == "assign" and after.kids:
                    s.values += [Value(after.kids[0].v, x, n.a, "is") for x in _split(after.kids, ",")[1:]]
                elif base is not None and base.k == "name":
                    s.values.append(Value(base.v, after.kids, n.a, "put"))
            elif (
                n.k == "name"
                and not (after is not None and (after.k == "(" or after.v in ("=", "=>", ":")))
                and not (before and before.v in (".", "?.", "function"))
            ):
                s.bare.add(n.v)
            for inner in n.kids if n.k == "tpl" else [n.kids] if n.kids else ():
                self._walk(s, inner)

    @staticmethod
    def _title(nodes: list, i: int) -> str:
        """The name of a function that is assigned: x = ..., x: ..., a.x = ..."""
        return nodes[i - 2].v if i > 1 and nodes[i - 1].v in ("=", ":") and nodes[i - 2].k in ("name", "str") else ""

    @staticmethod
    def _function(s, nodes, i, name, params, body, block, end) -> None:
        f = Fn(name.strip("'\""), [_binds(p) for p in _split(params, ",")] if params else [], body, block, nodes[i].a, end)
        s.fns.append(f)
        s.starts[f.a] = f

    @staticmethod
    def _assigned(s, nodes, i, before) -> None:
        value, kind, declares = _expression(nodes, i + 1), "is", ("const", "let", "var")
        if before.k == "{" or before.k == "[" and (i == 1 or before.nl or nodes[i - 2].k == "op" or nodes[i - 2].v in declares):
            declared = i > 1 and nodes[i - 2].v in declares
            names = _binds([before]) if declared or before.k == "[" else {}
        elif before.k == "name" and not (i > 1 and nodes[i - 2].v in (".", "?.")):
            names, j = {before.v: ()}, i - 2
            while j > 0 and nodes[j].v != ";" and (nodes[j].v == "," or not nodes[j + 1].nl) and nodes[j].v not in declares:
                j -= 1
            declared = j >= 0 and nodes[j].v in declares
        else:  # a.b = value, a[b] = value: something new in a
            j = _start(nodes, i - 1)
            way = tuple(n.v if n.k == "name" else _step(n) for n in nodes[j + 1 : i] if n.k in ("name", "[", "("))
            root, *way = way if nodes[j].v == "window" else (nodes[j].v if nodes[j].k == "name" else "this", *way)
            names, kind = {} if root in ("this", "document") or not isinstance(root, str) else {root: tuple(way)}, "set" if way else "is"
            declared = False
            if before.k == "name" and MARKUP.match(before.v):
                s.keys.setdefault(before.v, []).append(value)
        for x, way in names.items():
            s.values.append(Value(x, value, nodes[i].a, kind, way))
            if declared:
                s.declared.append((x, before.a))

    def _nest(self, s: Script) -> None:
        """Puts every function into the one around it and every assignment to the function its name belongs to."""
        s.fns.sort(key=lambda f: (f.a, -f.b))
        s.begins = [f.a for f in s.fns]
        for i, f in enumerate(s.fns):
            g = s.fns[i - 1] if i else None
            while g is not None and g.b < f.b:
                g = g.up
            f.up = g
            f.own = {x for p in f.params for x in p}
        for name, at in s.declared:
            f = s.around(at)
            if f is not None:
                f.own.add(name)
        for v in s.values:
            f = s.scope(v.name, v.at)
            self._values.setdefault((s.rel, f.a if f else -1, v.name), []).append(v)

    # ---- asking ----------------------------------------------------------------------------------------------------------

    def raw(self, rel: str, at: int) -> list[tuple[str, str, int]]:
        """Only parts whose name says that they are text: of `row.stops` nobody can tell from the page that it is a number."""
        s = self.scripts[rel]
        if at not in s.at:
            return []
        nodes, i = s.at[at]
        key = re.search(r"['\"](\w+)['\"]\s*\)?[^\n;]{0,40}$", s.text[max(0, at - 90) : at])  # if (key === 'html') el.innerHTML = value
        if key and MARKUP.match(key[1]) and "=" in s.text[max(0, at - 90) : at][: key.start()][-4:]:
            found = [x for t in self.scripts.values() for value in t.keys.get(key[1], ()) for x in self._bad(t, value, {})]
        else:
            found = self._bad(s, _expression(nodes, i), {})
        return [x for x in dict.fromkeys(found) if self._says_text(x)]

    def _open(self, part: tuple, found: list | None) -> list:
        """[part] when what was found at the source of this value leaves it unsafe."""
        if found:
            self._sources[part] = found
        return [part] if found is None or found else []

    def _says_text(self, part: tuple) -> bool:
        return _is_text(part[0]) and (part not in self._sources or any(_is_text(x[0]) or x[0][0] == "\0" for x in self._sources[part]))

    @staticmethod
    def _part(s, nodes) -> list[tuple[str, str, int]]:
        return [(re.sub(r"\s+", " ", s.text[nodes[0].a : nodes[-1].b])[:60], s.rel, nodes[0].a)]

    def _once(self, key: tuple, look) -> list | None:
        """The answer for one name, function or place, looked up once. What leads back to itself adds nothing the second time."""
        if key not in self._done:
            self._done[key] = []
            out = look()
            self._done[key] = None if out is None else list(dict.fromkeys(out))
        return self._done[key]

    def _bad(self, s: Script, nodes: list, env: dict) -> list:
        """The parts of an expression that are not safe as HTML."""
        while nodes and nodes[0].k == "name" and nodes[0].v in ("await", "return", "new"):
            nodes = nodes[1:]
        if not nodes or any(n.v == "=>" for n in nodes[:3]) or nodes[0].v in ("function", "async", "class"):
            return []
        ways = _ways(nodes)
        if len(ways) != 1 or ways[0] is not nodes:
            return [x for way in ways for x in self._bad(s, way, env)]
        ops = {n.v for n in nodes if n.k == "op"}
        if ops & _COMPARES or nodes[0].k == "op" and nodes[0].v in ("!", "~", "-", "+") and "+" not in ops - {nodes[0].v}:
            return []
        if "+" in ops:
            return [x for part in _split(nodes, "+") for x in self._bad(s, part, env)]
        if ops & {"-", "*", "/", "%", "**", "++", "--"} or nodes[0].v in ("typeof", "void", "delete"):
            return []
        return self._chain(s, nodes, env)

    def _chain(self, s, nodes, env) -> list:
        last, head = nodes[-1], nodes[:-1]
        if head and head[-1].k == "op" and head[-1].v == "?." and last.k in ("(", "["):
            head = head[:-1]
        if last.k in ("str", "num", "re"):
            return []
        if last.k == "tpl":
            return [x for part in last.kids for x in self._bad(s, part, env)]
        if last.k == "(":
            return self._call(s, head, last, env) if head else self._bad(s, _split(last.kids, ",")[-1], env)
        if last.k == "[" and not head:
            return [x for part in _split(last.kids, ",") for x in self._bad(s, [n for n in part if n.v != "..."], env)]
        if last.k == "{" and not head:
            return self._table(s, last, env)
        if last.k == "name" and not head:
            return self._name(s, last, env)
        if last.k == "[" or last.k == "name" and len(head) > 1 and head[-1].v in (".", "?."):
            if last.k == "name":
                if NUMBER.match(last.v) or last.v in ("innerHTML", "outerHTML") or TRANSLATES.match(head[-2].v) and len(head) == 2:
                    return []
                if MARKUP.match(last.v):
                    built = [
                        (t, x) for t in self.scripts.values() for x in t.keys.get(last.v, ()) if not (x and x[0].v == "JSON")
                    ]  # { body: JSON.stringify(...) } belongs to fetch
                    if built:
                        return self._once(("key", last.v), lambda: [x for t, value in built for x in self._bad(t, value, {})])
                    if self.sent is not None and last.v not in self.sent:
                        return []
                if len(head) == 2 and head[0].v == "window":
                    return self._name(s, last, env)
                head = head[:-1]
            if not self._chain(s, head, env):
                return []
            return self._open(self._part(s, nodes)[0], self._exact(s, nodes, ()))
        return self._part(s, nodes)

    def _table(self, s, table, env) -> list:
        out = []
        for part in _split(table.kids, ","):
            colon = next((i for i, n in enumerate(part) if n.k == "op" and n.v == ":"), None)
            if colon is not None:
                out += self._bad(s, part[colon + 1 :], env)
            elif part and part[-1].k != "{":
                out += self._bad(s, [n for n in part if n.v != "..."], env)
        return out

    def _call(self, s, head, args, env) -> list:
        given = _split(args.kids, ",") if args.kids else []
        name = head[-1].v if head[-1].k == "name" else ""
        base = head[:-2] if len(head) > 2 and head[-2].v in (".", "?.") else []
        mine = self._functions(s, name) if name and (not base or name not in KEEPS and name not in ("map", "join", "replace", "forEach")) else []
        if ESCAPES.search(name) or any(f.escapes for _, f in mine):
            return []
        if not mine and len(head) == 1 and head[0].k == "(" and (f := self._literal_function(s, head[0].kids)):
            mine = [(s, f)]
        if mine:
            passed = [self._bad(s, g, env) for g in given]
            return [x for t, f in mine for x in self._returned(t, f, passed)]
        if not base:
            if name in NUMERIC_CALLS or TRANSLATES.match(name) or re.match(r"(?i)format|fmt", name):
                return []
            return self._bad(s, given[0], env) if name == "String" and given else self._part(s, [*head, args])
        root = base[0].v if len(base) == 1 else ""
        if NUMERIC_METHODS.match(name) or root in ("Math", "Number", "performance") or name == "html" and not given or TRANSLATES.match(root):
            return []
        if root in ("Object", "Array", "JSON", "String") and given:
            return self._mapped(s, given[1], self._bad(s, given[0], env), env) if name == "from" and len(given) > 1 else self._bad(s, given[0], env)
        if name in ("replace", "replaceAll") and given:
            text = s.text[base[0].a : args.b]
            if self._escapes(text, "&lt;" in text or "&#" in text):
                return []
            return self._bad(s, base, env) + (self._bad(s, given[1], env) if len(given) > 1 else [])
        inside = self._bad(s, base, env)
        if name in ("map", "flatMap") and given:
            return self._mapped(s, given[0], inside, env)
        if name in ("reduce", "reduceRight") and given:
            f = self._literal_function(s, given[0])
            return (
                self._returned(s, f, [self._bad(s, given[1], env) if len(given) > 1 else inside, inside, []], env) if f else self._part(s, given[0])
            )
        if name in KEEPS or name in ("join", "concat", "fill", "padStart", "padEnd", "repeat", "with"):
            return inside + ([x for g in given for x in self._bad(s, g, env)] if name in ("join", "concat", "fill", "padStart", "padEnd") else [])
        return self._part(s, [*head, args])

    def _mapped(self, s, given, item, env) -> list:
        f = self._literal_function(s, given)
        if f:
            return self._returned(s, f, [item, []], env)
        name = given[0].v if len(given) == 1 else ""
        if ESCAPES.search(name) or name in NUMERIC_CALLS:
            return []
        mine = self._functions(s, name)
        return [x for t, f in mine for x in self._returned(t, f, [item, []])] if mine else self._part(s, given) if given else item

    @staticmethod
    def _literal_function(s, nodes) -> Fn | None:
        return s.starts.get(nodes[0].a) if nodes else None

    def _functions(self, s, name: str) -> list[tuple[Script, Fn]]:
        known = self._named.get(name, []) if name else []
        return [x for x in known if x[0] is s] or known

    def _returned(self, s, f: Fn, passed: list, env: dict | None = None) -> list:
        """What a function gives back unsafe when it is called with these arguments ([] for a safe one)."""
        if f.escapes:
            return []
        marks = {
            i: ((f"\0{f.a}:{i}", s.rel, -1),) for i, bad in enumerate(passed) if bad
        }  # stands for the argument, so that one look serves every call
        inner = {
            **(env or {}),
            **{
                (s.rel, f.a, x): ((x, s.rel, f.a),) if way and i in marks else marks.get(i, ())
                for i, names in enumerate(f.params)
                for x, way in names.items()
            },
        }
        out = self._once((s.rel, f.a, frozenset(inner.items())), lambda: [x for r in self._results(s, f) for x in self._bad(s, r, inner)])
        back = {mark[0]: passed[i] for i, mark in marks.items()}
        return [y for x in out for y in back.get(x, [x])]

    @staticmethod
    def _results(s, f: Fn) -> list[list]:
        """The expressions a function gives back."""
        if not f.block:
            return [f.body]
        out, todo = [], [f.body]
        for nodes in todo:
            for i, n in enumerate(nodes):
                if n.k == "name" and n.v == "return" and s.around(n.a) is f:
                    out.append(_expression(nodes, i + 1, commas=True) if i + 1 < len(nodes) and not nodes[i + 1].nl else [])
                elif n.k in ("{", "("):
                    todo.append(n.kids)
        return out

    def _name(self, s, n, env) -> list:
        name = n.v
        if name in CONSTANT:
            return []
        f = s.scope(name, n.a)
        at = next((i for i, names in enumerate(f.params) if name in names), None) if f else None
        found = self._assignments(s, f, name)
        last = max((v.at for t, v in found if t is s and v.kind == "is" and not v.way and self._replaces(s, v, n.a)), default=-1)
        if last >= 0:  # `text = escapeHtml(text)`: what it was before does not matter below that line
            found, at = [(t, v) for t, v in found if t is s and v.at >= last], None
        rest = self._sum(found, name, n, env, (s.rel, f.a if f else -1, name, last)) if found else []
        if at is not None:
            known = env.get((s.rel, f.a, name))
            if known == ():
                return rest
            if f.params[at][name]:
                return rest + self._open(self._part(s, [n])[0], self._exact(s, [n], ()))
            return rest + (list(known) if known is not None else self._parameter(s, f, at, n))
        return rest if found else [] if self._functions(s, name) or NUMBER.match(name) else self._part(s, [n])

    @staticmethod
    def _replaces(s, v: Value, use: int) -> bool:
        """The assignment stands before the use, in a block around it, and under no condition of its own."""
        nodes, i = s.at.get(v.at, ([], 0))
        if i < 1 or not v.nodes or not v.nodes[-1].b <= use < nodes[-1].b:
            return False
        before = nodes[i - 2] if i > 1 else None
        if before is None:
            return True
        guarded = before.k == "(" and i > 2 and nodes[i - 3].v in ("if", "for", "while")
        return (nodes[i - 1].nl or before.v in (";", "let", "const", "var")) and not guarded \
            and before.v not in ("else", "do", "&&", "||", "?", ":", "=>")

    def _assignments(self, s, f: Fn | None, name: str) -> list[tuple[Script, Value]]:
        here = self._values.get((s.rel, f.a if f else -1, name), ())
        return [(s, v) for v in here] or (
            [] if f else [(t, v) for t in self.scripts.values() if t is not s for v in self._values.get((t.rel, -1, name), ())]
        )

    def _sum(self, found, name, n, env, key) -> list:
        """Unsafe when anything ever assigned to it is; named are the parts of the assignment, or the name itself after `const { name } = data`."""

        def look():
            for t, v in found:
                for part in _split(v.nodes, ",") if v.kind == "put" else [v.nodes]:
                    part = [y for y in part if y.v != "..."]
                    bad = self._bad(t, part, env)
                    if bad and v.way and v.kind == "is":
                        bad = self._open((name, t.rel, v.at), self._exact(t, part, v.way))
                    yield from bad

        return self._once((*key, frozenset(env.items())), look)

    def _parameter(self, s, f: Fn, at: int, n) -> list:
        """A parameter of a function that nobody called on the way here: the callback of a list, or whatever its callers pass."""
        if NUMBER.match(n.v):
            return []
        base = self._list_of(s, f)
        if base:
            return [] if at == 1 else self._bad(s, base, {}) and self._part(s, [n])
        calls = self._callers(s, f)
        if not calls:
            return self._part(s, [n])
        bad = self._once(("callers", s.rel, f.a, at), lambda: [x for t, given in calls if at < len(given) for x in self._bad(t, given[at], {})])
        return bad and self._part(s, [n]) if f.params[at][n.v] else bad

    @staticmethod
    def _list_of(s, f: Fn) -> list:
        """The list whose items a callback gets: rows in rows.map(f)."""
        nodes, i = s.first.get(f.a, ([], 0))
        if i > 2 and nodes[i - 1].v in ("map", "forEach", "filter", "flatMap", "each", "find") and nodes[i - 2].v in (".", "?."):
            return nodes[_start(nodes, i - 3) : i - 2]
        return []

    def _callers(self, s, f: Fn) -> list[tuple[Script, list]]:
        """[(script, its arguments)] of every call of a function by its name."""
        return [
            (t, _split(nodes[i].kids, ","))
            for t in self.scripts.values()
            if f.name and any(g is f for _, g in self._functions(t, f.name))
            for nodes, i in t.calls.get(f.name, ())
        ]

    # ---- one entry of an object or a list that the page itself writes ----------------------------------------------------

    def _exact(self, s, nodes: list, way: tuple, depth: int = 0) -> list | None:
        """The unsafe parts of what stands at this place, `("*", "label")` for the label of any item. None when its source is not in sight."""
        while nodes and nodes[0].k == "name" and nodes[0].v in ("await", "return"):
            nodes = nodes[1:]
        if not nodes or depth > 14 or len(way) > 6:
            return None
        if depth and not way:
            return self._bad(s, nodes, {})
        return self._once(("exact", s.rel, nodes[0].a, nodes[-1].b, way), lambda: self._follow(s, nodes, way, depth + 1))

    def _all(self, rows) -> list | None:
        out = []
        for row in rows:
            if row is None:
                return None
            out += row
        return out

    def _follow(self, s, nodes, way, depth) -> list | None:
        ways = _ways(nodes)
        if len(ways) != 1 or ways[0] is not nodes:
            return self._all(self._exact(s, x, way, depth) for x in ways if x)
        last, head = nodes[-1], nodes[:-1]
        if not head and (last.k in ("str", "num", "re") or last.v in CONSTANT):
            return []
        if {n.v for n in nodes if n.k == "op"} - {".", "?."} or last.k == "tpl":
            return None if way else self._bad(s, nodes, {})
        if head and head[-1].v == "?." and last.k in ("(", "["):
            head = head[:-1]
        if not head and last.k in ("{", "["):
            return self._entry(s, last, way, depth) if way else self._bad(s, nodes, {})
        if last.k == "(":
            return self._exact(s, _split(last.kids, ",")[-1], way, depth) if not head else self._made(s, head, last, way, depth)
        if last.k == "[":
            return self._exact(s, head, (_step(last), *way), depth)
        if last.k == "name" and len(head) > 1:
            return self._place(s, last, way, depth) if len(head) == 2 and head[0].v == "window" else self._exact(s, head[:-1], (last.v, *way), depth)
        return self._place(s, last, way, depth) if last.k == "name" else None

    def _entry(self, s, table, way, depth) -> list | None:
        step, rest, out = way[0], way[1:], []
        parts = [p for p in _split(table.kids, ",") if p]
        if table.k == "[":
            if step != "*" and not isinstance(step, int):
                return []
            chosen = parts[step : step + 1] if step != "*" and not any(p[0].v == "..." for p in parts) else parts
            return self._all(self._exact(s, p[1:], way, depth) if p[0].v == "..." else self._exact(s, p, rest, depth) for p in chosen)
        for p in reversed(parts):  # the last one wins
            if p[0].v == "...":
                got, final = self._exact(s, p[1:], way, depth), False
            elif step == "*" or p[0].k == "[" or p[0].v.strip("'\"") == str(step):
                got, final = self._exact(s, p[2:] if len(p) > 2 and p[1].v == ":" else p[:1], rest, depth), step != "*" and p[0].k != "["
            else:
                continue
            if got is None:
                return None
            out += got
            if final:
                break
        return out

    def _made(self, s, head, args, way, depth) -> list | None:
        """The same for what a call gives back."""
        given = _split(args.kids, ",") if args.kids else []
        name = head[-1].v if head[-1].k == "name" else ""
        base = head[:-2] if len(head) > 2 and head[-2].v in (".", "?.") else []
        if base and base[0].v == "Object" and given:
            if name == "values":
                return self._exact(s, given[0], ("*", *way[1:]), depth)
            if name in ("entries", "keys"):
                if name == "entries" and len(way) > 1 and way[1] == 1:
                    return self._exact(s, given[0], ("*", *way[2:]), depth)
                return None if self._exact(s, given[0], ("*",), depth) is None else []
            return self._all(self._exact(s, g, way, depth) for g in given) if name in ("assign", "freeze") else None
        if base and way and name in ("filter", "slice", "sort", "reverse", "toSorted", "toReversed", "concat"):
            return self._exact(s, base, way, depth) if name != "concat" else self._all(self._exact(s, x, way, depth) for x in (base, *given))
        if base and name in ("find", "pop", "shift", "at"):
            return self._exact(s, base, ("*", *way), depth)
        f = self._literal_function(s, given[0] if name == "map" and given else head[0].kids if len(head) == 1 and head[0].k == "(" else [])
        if name == "map" and base:
            if not way or not given or way[0] != "*" and not isinstance(way[0], int):
                return None
            way = way[1:]
            name = given[0][0].v if len(given[0]) == 1 else ""
        elif base and name in KEEPS:
            return None
        mine = [(s, f)] if f else self._functions(s, name)
        return (
            self._all(self._exact(t, r, way, depth) for t, f in mine for r in self._results(t, f))
            if mine
            else None
            if way
            else self._bad(s, [*head, args], {})
        )

    def _place(self, s, n, way, depth) -> list | None:
        name = n.v
        f = s.scope(name, n.a)
        found = self._assignments(s, f, name)
        rows = [self._stored(t, v, way, depth) for t, v in found]
        at = next((i for i, names in enumerate(f.params) if name in names), None) if f else None
        if at is None:
            return self._all(rows) if rows else None
        way = (*f.params[at][name], *way)
        base = self._list_of(s, f)
        if base:
            rows.append([] if at == 1 else self._exact(s, base, ("*", *way), depth))
        else:
            calls = self._callers(s, f)
            if not calls or any(f.name in t.bare for t in self.scripts.values()):
                return None
            rows += [self._exact(t, given[at], way, depth) for t, given in calls if at < len(given)]
        return self._all(rows)

    def _stored(self, s, v: Value, way, depth) -> list | None:
        if v.kind == "is":
            return self._exact(s, v.nodes, (*v.way, *way), depth)
        if not way:
            return self._bad(s, v.nodes, {})
        if v.kind == "put":
            return self._all(self._exact(s, p, way[1:], depth) for p in _split(v.nodes, ",") if p) if way[0] == "*" or isinstance(way[0], int) else []
        if any("*" not in (a, b) and a != b for a, b in zip(way, v.way)):
            return []
        return self._exact(s, v.nodes, way[len(v.way) :], depth)
