"""JavaScript and TypeScript on the server: what the arguments of a client reach.

    handlers(rel, text, net, others) -> [Handler]       text without comments (Code.foreign), net: names opened with RegisterNetEvent,
                                                        others: the texts of the other server files, where a check may be defined
    pasted_sql(text)           -> [(position, SQL so far, expression)]

Read by patterns, not parsed. Values are followed through declarations, destructuring and loops of the handler, not into other functions;
of a function in a condition, `if (!allowed(src)) return`, what it asks before it answers is read as well.
The sinks have the form of taint_calls.Sink, so the rules judge both languages alike. In doubt a value counts as checked.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from functools import lru_cache

from . import luaparse as lp
from .jslite import closing, line_of, strip
from .taint_calls import HAS, JOB, LIMIT, MONEY, NEAR, PERM, PLAYER_OF, Sink, classify

OPENS = {"onNet": ("event", 0), "addNetEventListener": ("event", 0), "on": ("event", 0), "onClientCallback": ("callback", 1), "RegisterCommand": ("command", 1), "addCommand": ("command", 1)}
HEAD = re.compile(rf"(?<![.\w$])({'|'.join(OPENS)})\s*(?:<[^()\n]*>)?\s*\(\s*([\"'`])([^\"'`$\n]+)\2\s*,\s*")
FUNCTION = re.compile(r"(?:async\s+)?(?:function\b\s*[\w$]*\s*)?(?:(\()|([A-Za-z_$][\w$]*)\s*=>)")
CHAIN = re.compile(r"(?<![.\w$])([A-Za-z_$][\w$]*)((?:\s*\??\.\s*[A-Za-z_$][\w$]*)*)")
KEEPS = re.compile(r"(?:^|\.)(?:Number|parseInt|parseFloat|String|BigInt|Math\.\w+|JSON\.(?:parse|stringify)|Object\.(?:values|keys|entries)|trim|toString|toLowerCase|toUpperCase|toFixed|slice|substring|concat|joaat|GetHashKey)$")
ROUNDS = re.compile(r"(?:^|\.)(?:Math\.(?:floor|round|ceil|trunc)|parseInt)$")
DECLARE = re.compile(r"\b(?:const|let|var)\s+(?:([A-Za-z_$][\w$]*)|([{\[]))|(?<![.\w$])([A-Za-z_$][\w$]*)\s*=(?![=>])")
CALL = re.compile(r"(?<![\w$])((?:[A-Za-z_$][\w$]*(?:\([^()]*\))?\s*(?:\??\.\s*|\[\s*[\"'`][^\"'`]*[\"'`]\s*\]\s*(?:\.\s*)?))*[A-Za-z_$][\w$]*)\s*(?:<[^()\n]*>)?\s*\(")
LUA = {"emitNet": "TriggerClientEvent", "fetch": "PerformHttpRequest", "axios.get": "PerformHttpRequest", "eval": "load"}
COMPARE = re.compile(r"(.+?)(<=|>=|(?<![=!])==?=?|!==?|<|>)(.+)", re.S)
WORDS = {"const", "let", "var", "await", "async", "function", "return", "new", "typeof", "if", "for", "while", "switch", "true", "false", "null", "undefined", "of", "in", "source", "src"}


@dataclass
class Handler:
    kind: str
    name: str
    rel: str
    line: int
    args: list[str]
    open: bool = True
    note: str = ""
    sinks: list[Sink] = field(default_factory=list)
    checks: dict[str, int] = field(default_factory=dict)
    tainted_loops: tuple = ()
    side: str = "server"
    first: int = 0
    fn: None = None      # nothing the simulator could run

    @property
    def params(self) -> list[str]:
        return self.args


def handlers(rel: str, text: str, net, others=()) -> list[Handler]:
    out, code = [], None
    for m in HEAD.finditer(text):
        kind, first = OPENS[m[1]]
        if m[1] == "on" and m[3] not in net:
            continue
        code = code or strip(text)
        fn = _function(code, m.end())
        if not fn:
            continue
        params, start, end = fn
        call = closing(code, code.index("(", m.end(1)))
        rest = code[end:call]
        closed = bool(re.match(r"\s*\}?\s*,\s*true\b", rest)) if m[1] == "RegisterCommand" else "restricted" in rest
        h = Handler(kind, m[3], rel, line_of(text, m.start()), [_label(p) for p in params[first:]], not (kind == "command" and closed),
                    ("restricted" if closed else "everyone") if kind == "command" else "")
        body = Body(h, text, code, params[first:], start, end)
        body.others = others
        body.run()
        out.append(h)
    return out


def split(code: str, a: int, b: int, by: str = ",") -> list[tuple[int, int]]:
    """Parts of code[a:b] between separators that stand outside every bracket."""
    out, i, start = [], a, a
    while i < b:
        if code[i] in "([{":
            i = closing(code, i)
        elif code.startswith(by, i):
            out.append((start, i))
            i += len(by) - 1
            start = i + 1
        i += 1
    if code[start:b].strip():
        out.append((start, b))
    return out


def _function(code: str, at: int, deep: bool = True) -> tuple[list[str], int, int] | None:
    """(parameters, start and end of the body) of the function literal, or of the named function, that stands at `at`."""
    m = FUNCTION.match(code, at)
    if m:
        if m[2]:
            params, i = [m[2]], m.end()
        else:
            shut = closing(code, m.start(1))
            params = [code[a:b].strip() for a, b in split(code, m.end(1), shut)]
            arrow = re.compile(r"\)\s*(?::[^={]*)?(?:=>\s*)?").match(code, shut)
            if not arrow:
                return None
            i = arrow.end()
        i += len(code[i:]) - len(code[i:].lstrip())
        if code[i:i + 1] == "{":
            return params, i + 1, closing(code, i)
        end = i
        while end < len(code) and code[end] not in ",;)":
            end = closing(code, end) + 1 if code[end] in "([{" else end + 1
        return params, i, end
    name = re.compile(r"[A-Za-z_$][\w$]*").match(code, at)
    return _named(code, name[0]) if name and deep else None


@lru_cache(maxsize=16384)
def _named(code: str, name: str) -> tuple[list[str], int, int] | None:
    there = re.search(
        rf"\bfunction\s+{re.escape(name)}\s*(?=\()|\b(?:const|let|var)\s+{re.escape(name)}\s*(?::[^=]+)?=\s*(?=async\b|function\b|\(|[\w$]+\s*=>)",
        code,
    )
    return _function(code, there.end(), False) if there else None


@lru_cache(maxsize=16384)  # bundles call the same helpers thousands of times
def asks(name: str, files: tuple, depth: int = 0) -> frozenset[str]:
    """Words in what a function of these files returns and tests: {'IsPlayerAceAllowed'} for `const ok = (src) => IsPlayerAceAllowed(src, right)`."""
    for code in files:
        fn = _named(code, name)
        if not fn:
            continue
        _, start, end = fn
        body = code[start:end]
        said = [body] if code[start - 1:start] != "{" else [m[1] for m in re.finditer(r"\breturn\b([^;}\n]*)", body)] + [
            body[m.end():closing(body, m.end() - 1)] for m in re.finditer(r"\bif\s*\(", body)]
        words = {w for text in said for m in CHAIN.finditer(text) for w in (m[1], *re.split(r"[\s?.]+", m[2])) if w and w not in WORDS}
        if depth < 2:
            words |= {w for text in said for m in re.finditer(r"(?<![.\w$])([A-Za-z_$][\w$]*)\s*\(", text) if m[1] not in WORDS and m[1] != name
                      for w in asks(m[1], files, depth + 1)}
        return frozenset(words)
    return frozenset()


def _label(param: str) -> str:
    return re.sub(r"\s*(?:\??:|=).*", "", param, flags=re.S) if param[:1] not in "{[" else "{ " + ", ".join(n for n, _ in _pattern(param)) + " }"


def _pattern(text: str) -> list[tuple[str, str]]:
    """[(local name, field)] of `{ a, b: c = 1 }: Type` or `[a, b]`."""
    shut = closing(text, 0)
    out = []
    for i, (a, b) in enumerate(split(text, 1, shut)):
        m = re.match(r"\s*(?:\.\.\.)?\s*([A-Za-z_$][\w$]*)\s*(?::\s*([A-Za-z_$][\w$]*))?", text[a:b])
        if m:
            out.append((m[2] or m[1], m[1] if text[0] == "{" else f"#{i}"))
    return out


class Body:
    """One handler, read from top to bottom."""

    def __init__(self, handler: Handler, text: str, code: str, params: list[str], start: int, end: int):
        self.h, self.text, self.code, self.start, self.end = handler, text, code, start, end
        self.env: dict[str, tuple[frozenset, frozenset]] = {}   # name -> (parts of the client's arguments in it, facts)
        self.asked: dict[str, tuple[frozenset, str, int]] = {}  # name -> (client values it was looked up with, what gave it, where)
        self.facts: list[tuple[int, int, tuple, str]] = []      # from, to, leaf, fact
        self.flags: list[tuple[int, int, str]] = []
        self.funds: tuple[int, int] | None = None
        self.others = ()
        for p in params:
            if p[:1] in "{[":
                self.env.update({n: (frozenset([(n,)]), frozenset()) for n, _ in _pattern(p)})
            else:
                name = _label(p).lstrip(". ")
                self.env[name] = (frozenset([(name,)]), frozenset())
        if not handler.open:
            self.flags.append((start, end, "perm"))

    def run(self) -> None:
        code, steps = self.code, []
        for m in DECLARE.finditer(code, self.start, self.end):
            steps.append((m.start(), "declare", m))
        for m in re.compile(r"\bfor\s*\(\s*(?:const|let|var)\s+([\w$]+|\[[^\]]*\]|\{[^}]*\})\s+of\s+").finditer(code, self.start, self.end):
            steps.append((m.start(), "each", m))
        for m in re.compile(r"\b(if|while|switch)\s*\(").finditer(code, self.start, self.end):
            steps.append((m.start(), "test", m))
        for m in CALL.finditer(code, self.start, self.end):
            steps.append((m.end() - 1, "call", m))
        for _, what, m in sorted(steps, key=lambda s: (s[0], s[1] == "call")):
            getattr(self, what)(m)

    # -- values
    def value(self, a: int, b: int) -> tuple[frozenset, frozenset, frozenset]:
        """(client values in code[a:b], facts about all of them, client values that only served as a key or went into a call)."""
        code, inside, asked, facts = self.code, set(), set(), None
        for m in CHAIN.finditer(code, a, b):
            if m[1] not in self.env or m[1] in WORDS:
                continue
            leaves, known = self.env[m[1]]
            path = [x for x in re.split(r"[\s?.]+", m[2]) if x]
            after = code[m.end():b].lstrip()[:1]
            if path and after == "(":
                method = path.pop()
                if not KEEPS.search(method) and method not in ("map", "filter", "reduce", "forEach"):
                    asked |= leaves
                    continue
            field = re.compile(r"\s*\[\s*(\d+)\s*\]").match(code, m.end(), b)
            leaves = frozenset((*leaf, *path, *(field.groups() if field else ()))[:5] for leaf in leaves)
            keep, got = self.around(a, m.start(), b)
            if keep:
                inside |= leaves
                facts = (known | got) if facts is None else facts & (known | got)
            else:
                asked |= leaves
        for m in re.finditer(r"\$\{", self.text[a:b]):  # strip() blanks what stands in a template
            i = a + m.end()
            shut = closing(self.text, i - 1)
            for c in CHAIN.finditer(self.text, i, min(shut, b)):
                if c[1] in self.env and c[1] not in WORDS and not re.search(r"[\[(]\s*\Z", self.text[i:c.start()]):
                    path = [x for x in re.split(r"[\s?.]+", c[2]) if x]
                    inside |= {(*leaf, *path)[:5] for leaf in self.env[c[1]][0]}
                    facts = self.env[c[1]][1] if facts is None else facts & self.env[c[1]][1]
        return frozenset(inside), frozenset(facts or ()), frozenset(asked - inside)

    def around(self, a: int, at: int, b: int) -> tuple[bool, set]:
        """Whether the value at `at` is still itself in the result of code[a:b], and what the functions around it prove."""
        code, got, i, depth = self.code, set(), at - 1, 0
        while i >= a:
            c = code[i]
            if c in ")]}":
                depth += 1
            elif c in "([{":
                if depth:
                    depth -= 1
                else:
                    before = re.search(r"([\w$]+(?:\s*\??\.\s*[\w$]+)*|[)\]])\s*\Z", code[a:i])
                    if c == "[" and before or c == "(" and before and not KEEPS.search(re.sub(r"[\s?]", "", before[1])):
                        return False, got
                    if c == "(" and before:
                        name = re.sub(r"[\s?]", "", before[1])
                        parts = split(code, i + 1, min(closing(code, i), b))
                        if ROUNDS.search(name):
                            got.add("int")
                        if name in ("Math.min", "Math.max") and any(not self.value(x, y)[0] for x, y in parts):
                            got |= {"max"} if name == "Math.min" else {"min"}
                        elif name == "Math.abs":
                            got.add("min")
            i -= 1
        return True, got

    def facts_at(self, leaves, at: int) -> frozenset:
        out = None
        for leaf in leaves:
            mine = {f for a, b, x, f in self.facts if a <= at < b and (x == leaf or f in ("known", "checked") and x == leaf[:len(x)])}
            out = mine if out is None else out & mine
        return frozenset(out or ())

    # -- statements
    def line_end(self, at: int) -> int:
        code = self.code
        while at < self.end:
            c = code[at]
            if c in "([{":
                at = closing(code, at)
            elif c in ";)]}," or c == "\n" and not re.match(r"\s*(?:[.?:+\-*/|&]|=>)", code[at:self.end]) and not re.search(r"(?:[=(,+\-*/|&?:]|=>|\bawait)\s*\Z", code[max(0, at - 40):at]):
                return at
            at += 1
        return self.end

    def declare(self, m) -> None:
        code = self.code
        if m[2]:
            shut = closing(code, m.start(2))
            names = _pattern(code[m.start(2):shut + 1])
            eq = code.find("=", shut)
            if eq < 0 or not re.fullmatch(r"\s*(?::[^=;]*)?", code[shut + 1:eq]):
                return
        else:
            names, eq = [(m[1] or m[3], "")], m.end() - 1 if m[3] else -1
            if m[1]:
                after = re.compile(r"\s*(?::(?:[^=;\n]|=>)*?)?=(?![=>])").match(code, m.end())
                if not after:
                    return
                eq = after.end() - 1
        a, b = eq + 1, self.line_end(eq + 1)
        inside, facts, asked = self.value(a, b)
        call = re.match(r"\s*(?:await\s+)?([\w$.?]+)", code[a:b])
        for name, part in names:
            if name in WORDS:
                continue
            self.env.pop(name, None)
            self.asked.pop(name, None)
            if inside:
                self.env[name] = (frozenset((*x, part)[:5] for x in inside) if part else inside, facts | self.facts_at(inside, a))
            else:
                self.asked[name] = (asked, re.sub(r"\?", "", call[1]) if call else "", a)

    def each(self, m) -> None:
        a = m.end()
        inside, _, asked = self.value(a, self.line_end(a))
        names = [n for n, _ in _pattern(m[1])] if m[1][0] in "[{" else [m[1]]
        for n in names:
            if inside:
                self.env[n] = (frozenset((*x, "#")[:5] for x in inside), frozenset())
            else:
                self.asked[n] = (asked, "", a)

    def test(self, m) -> None:
        code = self.code
        opened = m.end() - 1
        shut = closing(code, opened)
        body = re.compile(r"\s*").match(code, shut + 1).end()
        block = closing(code, body) if code[body:body + 1] == "{" else self.line_end(body)
        leaves = m[1] == "if" and bool(re.search(r"(?:\breturn\b[^;}\n]*|\bthrow\b[^;}\n]*|\bcontinue\b|\bbreak\b)[;\s}]*\Z", code[body:block + 1]))
        if m[1] == "switch":
            inside, _, asked = self.value(opened + 1, shut)
            self.facts += [(body, block, x, "known") for x in inside | asked]
            return
        self.condition(opened + 1, shut, True, body, block)
        if leaves:
            self.condition(opened + 1, shut, False, block, self.end)

    def condition(self, a: int, b: int, holds: bool, start: int, end: int) -> None:
        """What is known between start and end when the condition code[a:b] is true (holds) or false."""
        for x, y in [p for s, e in split(self.code, a, b, "||") for p in split(self.code, s, e, "&&")]:
            yes = holds
            part = self.code[x:y]
            while True:
                lead = re.match(r"\s*(!(?!=)\s*)?(\((?=.*\)\s*\Z))?", part, re.S)
                if not lead[0].strip():
                    break
                if lead[1]:
                    yes = not yes
                x += lead.end()
                if lead[2]:
                    y = closing(self.code, x - 1)
                    self.condition(x, y, yes, start, end)
                    break
                part = self.code[x:y]
            else:
                continue
            if lead[2]:
                continue
            self.part(x, y, yes, start, end)

    def part(self, a: int, b: int, yes: bool, start: int, end: int) -> None:
        code, text = self.code[a:b], self.text[a:b]
        inside, _, asked = self.value(a, b)
        put = lambda leaves, *facts: self.facts.extend((start, end, x, f) for x in leaves for f in facts)  # noqa: E731
        words = [w for m in CHAIN.finditer(code) for w in (m[1], *re.split(r"[\s?.]+", m[2])) if w and w not in WORDS]
        for name in {m[1] for m in CHAIN.finditer(code)} & self.asked.keys():
            leaves, giver, at = self.asked[name]
            words += giver.split(".")
            sink = next((s for s in self.h.sinks if s.kind in ("money-", "item-") and at <= getattr(s, "at", -1) <= self.line_end(at)), None)
            if sink:
                sink.used = True
                self.flags.append((start, end, "paid"))
            elif not PLAYER_OF.match(giver.split(".")[-1]):
                put(leaves, "known", "checked")
            else:
                put(leaves, "exists")
        deeper = {
            w for m in re.finditer(r"(?<![.\w$])([A-Za-z_$][\w$]*)\s*\(", code) if m[1] not in WORDS for w in asks(m[1], (self.code, *self.others))
        }
        for rx, flag in ((PERM, "perm"), (JOB, "job"), (NEAR, "distance"), (LIMIT, "cooldown"), (HAS, "funds"), (MONEY, "funds")):
            if any(rx.search(w) for w in words) or flag != "funds" and any(rx.search(w) for w in deeper):
                self.flags.append((start, end, flag))
                if flag == "funds":
                    self.funds = self.funds or (a, b)
        if re.search(r"Date\.now|GetGameTimer", code) or any(re.search(r"^last|time|until|next", w, re.I) for w in words if w not in self.env):
            self.flags.append((start, end, "cooldown"))
        elif re.search(r"GetEntityCoords", code):
            self.flags.append((start, end, "distance"))
        elif not inside and [w for w in words if not PLAYER_OF.match(w)]:
            self.flags.append((start, end, "state"))
        if asked:
            put(asked, "known", "checked")
        kind = re.match(r"\s*typeof\s+", code)
        if kind:
            want = re.search(r"([=!])==?\s*[\"'`](\w+)", text)
            if want and (want[1] == "=") == yes:
                put(inside, {"number": "number", "string": "string"}.get(want[2], "typed"))
            return
        proof = re.match(r"\s*(?:Number\s*\.\s*(isInteger|isSafeInteger|isFinite|isNaN)|(isNaN|isFinite))\s*\(", code)
        if proof:
            leaves = self.value(a + proof.end(), b)[0] or inside | asked
            name = proof[1] or proof[2]
            self.facts = [f for f in self.facts if not (f[0] == start and f[2] in leaves and f[3] in ("known", "checked"))]
            if name.startswith("isNaN") != yes:
                put(leaves, "number", "finite", *(["int"] if "Integer" in name else []))
            return
        m = COMPARE.fullmatch(code)
        if not m:
            return
        cut = a + m.start(3)
        left, right = self.value(a, a + m.end(1))[0], self.value(cut, b)[0]
        if m[2][0] in "<>":
            if left and not right:
                small = m[2][0] == "<"
            elif right and not left:
                left, small = right, m[2][0] == ">"
            else:
                return
            put(left, "max" if small == yes else "min", *(["finite"] if yes else []))
        elif bool(left) != bool(right) and (m[2][0] == "=") == yes and not re.fullmatch(r"\s*(?:null|undefined|true|false|)\s*", self.code[cut:b] if left else m[1]):
            put(left or right, "known")

    # -- calls
    def call(self, m) -> None:
        code, opened = self.code, m.end() - 1
        raw = re.sub(r"\s", "", self.text[m.start(1):m.end(1)])
        name = re.sub(r"\[[\"'`]([^\"'`]*)[\"'`]\]\.?", r".\1.", raw).replace("?.", ".").rstrip(".")
        last = name.split(".")[-1]
        if last in ("if", "for", "while", "switch", "function", "catch", "return"):
            return
        shut = min(closing(code, opened), self.end)
        spans = split(code, opened + 1, shut)
        lua = LUA.get(name, name)
        ext = re.match(r"(?:global\.)?exports\.(.+)\.(\w+)$", lua)
        lua = f"exports.{ext[1]}:{ext[2]}" if ext else re.sub(r"^(?:oxmysql|mysql|db)\.(?=\w+$)", "MySQL.", lua, flags=re.I)
        args = [self._node(a, b) for a, b in spans]
        row = classify(lp.Node("Method" if ext else "Call", 0, args=args, fn=lp.Node("Name", 0, name=lua, decl=None), name=last), lua)
        if not row or row[0] == "server" or lua == "load" and name != "eval":
            return
        kind, roles = row
        got = {}
        for role, i in roles.items():
            if i < len(spans) and not (role == "params" or role == "coords"):
                inside, facts, _ = self.value(*spans[i])
                got[role] = (inside, facts | self.facts_at(inside, opened), frozenset())
        if kind == "send" and len(spans) > 1 and re.fullmatch(r"\s*-1\s*", code[slice(*spans[1])]):
            kind = "broadcast"
        before = re.split(r"[;{}]|(?<![=(,+\-*/|&?:\s])[ \t]*\n", code[self.start:m.start()])[-1]
        flags = {}
        for a, b, flag in self.flags:
            if a <= opened < b:
                flags.setdefault(flag, line_of(code, a))
        s = Sink(kind, name, self.h.rel, line_of(code, m.start()), got, flags, bool(re.search(r"=(?!>)|\bif\b|\breturn\b|!|&&|\?", before)))
        s.at = m.start()
        if kind in ("money-", "item-") and self.funds and self.funds[1] < m.start() and not s.used and re.search(r"\bawait\b", code[self.funds[1]:m.start()].rsplit("\n", 1)[0]):
            s.race = (line_of(code, self.funds[0]), line_of(code, code.index("await", self.funds[1])))
        self.h.sinks.append(s)
        self.h.checks = {**{f: line_of(code, a) for a, _, f in reversed(self.flags)}}

    def _node(self, a: int, b: int) -> lp.Node:
        text = self.text[a:b].strip()
        return lp.Node("Str", 0, value=text[1:-1]) if text[:1] in "\"'`" and "${" not in text else lp.Node("Other", 0)


def in_js(fix: str) -> str:
    """A repair written in Lua, as JavaScript; a repair in words stays as it is."""
    if not re.search(r"then return end|os\.time|\{ value \}", fix):
        return fix
    for a, b in ((r"math\.type\((\S+?)\) ~= 'integer'", r"!Number.isInteger(\1)"), (r"local entry = Config\.", "const entry = Config."), (r"\blocal\b", "const"), (r"\bif (.+?) then return end", r"if (\1) return;"),
                 (r"os\.time\(\)", "Date.now() / 1000"), (r" or ", " || "), (r"\bnot ", "!"), (r" == ", " === "), (r"\{ value \}", "[value]"), (r"(\]|\)) (if|last)", r"\1; \2"), (r"1000 if", "1000; if"), (r"\.(\d+)\b", r"[\1]")):
        fix = re.sub(a, b, fix)
    return fix


QUERY = re.compile(r"\b(?:oxmysql|mysql|db|connection|conn|pool)\s*\.\s*\w+\s*(?:<[^()\n]*>)?\s*\(\s*(?=`)", re.I)


def pasted_sql(text: str) -> list[tuple[int, str, str]]:
    out = []
    for m in QUERY.finditer(text):
        end = re.compile(r"`(?:\\.|[^`\\])*`").match(text, m.end())
        for x in re.finditer(r"\$\{([^{}]*)\}", end[0]) if end else ():
            out.append((m.start(), end[0][1:x.start()], x[1].strip()))
    return out
