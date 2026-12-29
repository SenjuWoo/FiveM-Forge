"""CfxLua lexer and parser in plain Python: Lua 5.4 plus the syntax FiveM's VM adds.

Extensions (llex.c / lparser.c of citizenfx/lua): `hash` literals, compound assignment (+= -= *= /= <<= >>= &= |= ^=),
/* comments */, safe navigation (a?.b, a?[k], a?:m(), f?()), `a, b in t` unpacking, and { .flag, [k] } set fields.

    tree = parse(source)            # Node('Chunk'), names already resolved to their local declarations
    for node in walk(tree): ...     # every node, parents before children

Used by the manifest reader, `check`, `index` and `audit`. The engine's real compiler stays the authority on syntax.
"""
from __future__ import annotations

from typing import Iterator

from .luatokens import LuaSyntaxError, Token, tokenize

COMPOUND = {"+=", "-=", "*=", "/=", "<<=", ">>=", "&=", "|=", "^="}


class Decl:
    """One local variable, parameter or loop variable."""
    __slots__ = ("name", "line", "kind", "reads", "writes", "value", "attrib", "depth")

    def __init__(self, name, line, kind, value=None, attrib=None, depth=0):
        self.name, self.line, self.kind, self.value, self.attrib, self.depth = name, line, kind, value, attrib, depth
        self.reads, self.writes = 0, 0


class Node:
    """A syntax node: `k` is the kind, `line` where it starts, the other attributes depend on the kind.

    Statements and expressions that stand in the text on their own know it as source[a:b] (without a byte order mark).
    """
    a = b = 0

    def __init__(self, k: str, line: int, **kw):
        self.k, self.line = k, line
        self.__dict__.update(kw)

    def __repr__(self):
        return f"<{self.k}@{self.line}>"


_BIN = {"or": (1, 1), "and": (2, 2), "<": (3, 3), ">": (3, 3), "<=": (3, 3), ">=": (3, 3), "~=": (3, 3), "==": (3, 3), "|": (4, 4),
        "~": (5, 5), "&": (6, 6), "<<": (7, 7), ">>": (7, 7), "..": (9, 8), "+": (10, 10), "-": (10, 10), "*": (11, 11), "/": (11, 11),
        "//": (11, 11), "%": (11, 11), "^": (14, 13)}
_UNARY = 12


class Parser:
    def __init__(self, src: str):
        self.toks, self.comments = tokenize(src)
        self.i = 0
        self.scopes: list[dict] = [{}]
        self.decls: list[Decl] = []
        self.depth = 0  # function nesting
        self.varargs = [True]

    # -- tokens
    @property
    def tok(self) -> Token:
        return self.toks[self.i]

    def next(self) -> Token:
        t = self.toks[self.i]
        self.i += 1
        return t

    def accept(self, t: str) -> Token | None:
        if self.toks[self.i].t == t:
            return self.next()
        return None

    def expect(self, t: str, opener: str = "", line: int = 0) -> Token:
        tk = self.toks[self.i]
        if tk.t != t:
            where = f" (to close '{opener}' at line {line})" if opener and line != tk.line else ""
            raise LuaSyntaxError(tk.line, f"'{t if t != 'name' else '<name>'}' expected{where} near '{tk.v}'")
        self.i += 1
        return tk

    def span(self, node: Node, a: int) -> Node:
        node.a, node.b = a, self.toks[self.i - 1].b
        return node

    # -- scopes
    def declare(self, name: str, line: int, kind: str, value=None, attrib=None) -> Decl:
        d = Decl(name, line, kind, value, attrib, self.depth)
        self.scopes[-1][name] = d
        self.decls.append(d)
        return d

    def resolve(self, name: str) -> Decl | None:
        for s in reversed(self.scopes):
            if name in s:
                return s[name]
        return None

    # -- statements
    def chunk(self) -> Node:
        body = self.block()
        if self.tok.t != "eof":
            raise LuaSyntaxError(self.tok.line, f"'<eof>' expected near '{self.tok.v}'")
        return Node("Chunk", 1, body=body, comments=self.comments, decls=self.decls)

    def scoped(self) -> list[Node]:
        self.scopes.append({})
        b = self.block()
        self.scopes.pop()
        return b

    def block(self) -> list[Node]:
        out = []
        while True:
            t = self.tok.t
            if t in ("eof", "end", "else", "elseif", "until"):
                return out
            begin = self.tok.a
            if t == "return":
                line = self.next().line
                values = [] if self.tok.t in ("eof", "end", "else", "elseif", "until", ";") else self.exprlist()
                self.accept(";")
                out.append(self.span(Node("Return", line, values=values), begin))
                if self.tok.t not in ("eof", "end", "else", "elseif", "until"):
                    raise LuaSyntaxError(self.tok.line, f"'<eof>' expected near '{self.tok.v}'")
                return out
            s = self.statement()
            if s:
                out.append(self.span(s, begin))

    def statement(self) -> Node | None:
        tk = self.tok
        t, line = tk.t, tk.line
        if t == ";":
            self.next()
            return None
        if t == "if":
            clauses, orelse = [], None
            self.next()
            cond = self.expr()
            self.expect("then")
            clauses.append((cond, self.scoped()))
            while True:
                if self.accept("elseif"):
                    cond = self.expr()
                    self.expect("then")
                    clauses.append((cond, self.scoped()))
                elif self.accept("else"):
                    orelse = self.scoped()
                    self.expect("end", "if", line)
                    break
                else:
                    self.expect("end", "if", line)
                    break
            return Node("If", line, clauses=clauses, orelse=orelse)
        if t == "while":
            self.next()
            cond = self.expr()
            self.expect("do")
            body = self.scoped()
            end = self.expect("end", "while", line).line
            return Node("While", line, cond=cond, body=body, end=end)
        if t == "do":
            self.next()
            body = self.scoped()
            self.expect("end", "do", line)
            return Node("Do", line, body=body)
        if t == "for":
            return self.for_()
        if t == "repeat":
            self.next()
            self.scopes.append({})
            body = self.block()
            self.expect("until", "repeat", line)
            cond = self.expr()
            self.scopes.pop()
            return Node("Repeat", line, body=body, cond=cond, end=cond.line)
        if t == "function":
            self.next()
            nt = self.expect("name")
            target, method = self.name(nt, write=self.tok.t not in (".", ":")), False
            while self.tok.t in (".", ":"):
                method = self.next().t == ":"
                key = self.expect("name")
                target = Node("Index", key.line, obj=target, key=Node("Str", key.line, value=key.v), safe=False, dot=True)
                if method:
                    break
            fn = self.funcbody(line, method, dotted(target))
            return Node("Function", line, target=target, fn=fn, method=method)
        if t == "local":
            self.next()
            if self.accept("function"):
                nt = self.expect("name")
                d = self.declare(nt.v, nt.line, "function")
                fn = self.funcbody(line, False, nt.v)
                d.value = fn
                return Node("LocalFunction", line, decl=d, name=nt.v, fn=fn)
            names = []
            while True:
                nt = self.expect("name")
                attrib = None
                if self.accept("<"):
                    attrib = self.expect("name").v
                    if attrib not in ("const", "close"):
                        raise LuaSyntaxError(nt.line, f"unknown attribute '{attrib}'")
                    self.expect(">")
                names.append((nt, attrib))
                if not self.accept(","):
                    break
            values, table = [], None
            if self.accept("="):
                values = self.exprlist()
            elif self.accept("in"):
                table = self.suffixed()
            decls = [self.declare(nt.v, nt.line, "local", values[i] if i < len(values) else table, a) for i, (nt, a) in enumerate(names)]
            return Node("Local", line, decls=decls, values=values, table=table)
        if t == "::":
            self.next()
            name = self.expect("name").v
            self.expect("::")
            return Node("Label", line, name=name)
        if t == "break":
            self.next()
            return Node("Break", line)
        if t == "goto":
            self.next()
            return Node("Goto", line, name=self.expect("name").v)
        e = self.suffixed()
        t = self.tok.t
        if t in ("=", ",", "in"):
            targets = [e]
            while self.accept(","):
                targets.append(self.suffixed())
            for x in targets:
                self.assignable(x)
            if self.accept("in"):
                return Node("Assign", line, targets=targets, values=[], table=self.suffixed())
            self.expect("=")
            return Node("Assign", line, targets=targets, values=self.exprlist(), table=None)
        if t in COMPOUND:
            self.next()
            self.assignable(e)
            if e.k == "Name" and e.decl:
                e.decl.reads += 1
            return Node("Compound", line, op=t[:-1], target=e, value=self.expr())
        if e.k not in ("Call", "Method"):
            raise LuaSyntaxError(self.tok.line, f"syntax error near '{self.tok.v}'")
        return Node("CallStat", line, call=e)

    def assignable(self, e: Node) -> None:
        if e.k == "Name":
            if e.decl:
                e.decl.reads -= 1
                e.decl.writes += 1
                if e.decl.attrib:
                    raise LuaSyntaxError(e.line, f"attempt to assign to const variable '{e.name}'")
            e.write = True
        elif e.k != "Index":
            raise LuaSyntaxError(self.tok.line, f"syntax error near '{self.tok.v}'")

    def for_(self) -> Node:
        line = self.next().line
        first = self.expect("name")
        if self.accept("="):
            start = self.expr()
            self.expect(",")
            stop = self.expr()
            step = self.expr() if self.accept(",") else None
            self.expect("do")
            self.scopes.append({})
            d = self.declare(first.v, first.line, "loop")
            body = self.block()
            self.scopes.pop()
            end = self.expect("end", "for", line).line
            return Node("NumFor", line, decl=d, start=start, stop=stop, step=step, body=body, end=end)
        names = [first]
        while self.accept(","):
            names.append(self.expect("name"))
        self.expect("in")
        values = self.exprlist()
        self.expect("do")
        self.scopes.append({})
        decls = [self.declare(n.v, n.line, "loop") for n in names]
        body = self.block()
        self.scopes.pop()
        end = self.expect("end", "for", line).line
        return Node("GenFor", line, decls=decls, values=values, body=body, end=end)

    def funcbody(self, line: int, method: bool, name: str | None) -> Node:
        begin = self.expect("(").a
        self.depth += 1
        self.scopes.append({})
        params, vararg = [], False
        if method:
            self.declare("self", line, "self")
        while self.tok.t != ")":
            if self.accept("..."):
                vararg = True
                break
            nt = self.expect("name")
            params.append(self.declare(nt.v, nt.line, "param"))
            if not self.accept(","):
                break
        self.expect(")")
        self.varargs.append(vararg)
        body = self.block()
        self.varargs.pop()
        end = self.expect("end", "function", line).line
        self.scopes.pop()
        self.depth -= 1
        return self.span(Node("Func", line, params=params, vararg=vararg, body=body, name=name, end=end), begin)

    # -- expressions
    def exprlist(self) -> list[Node]:
        out = [self.expr()]
        while self.accept(","):
            out.append(self.expr())
        return out

    def expr(self, limit: int = 0) -> Node:
        tk = self.tok
        if tk.t in ("not", "-", "#", "~"):
            self.next()
            left = Node("Un", tk.line, op=tk.t, e=self.expr(_UNARY))
        else:
            left = self.simple()
        while True:
            self.span(left, tk.a)
            op = self.tok.t
            pr = _BIN.get(op)
            if not pr or pr[0] <= limit:
                return left
            line = self.next().line
            left = Node("Bin", line, op=op, l=left, r=self.expr(pr[1]))

    def simple(self) -> Node:
        tk = self.tok
        t = tk.t
        if t in ("int", "float"):
            self.next()
            return Node("Num", tk.line, value=tk.v, isint=t == "int")
        if t == "string":
            self.next()
            return Node("Str", tk.line, value=tk.v)
        if t == "hash":
            self.next()
            return Node("Hash", tk.line, value=tk.v)
        if t in ("nil", "true", "false"):
            self.next()
            return Node({"nil": "Nil", "true": "True", "false": "False"}[t], tk.line)
        if t == "...":
            if not self.varargs[-1]:
                raise LuaSyntaxError(tk.line, "cannot use '...' outside a vararg function near '...'")
            self.next()
            return Node("Vararg", tk.line)
        if t == "{":
            return self.table()
        if t == "function":
            self.next()
            return self.funcbody(tk.line, False, None)
        return self.suffixed()

    def name(self, tk: Token, write: bool = False) -> Node:
        d = self.resolve(tk.v)
        if d:
            if write:
                d.writes += 1
            else:
                d.reads += 1
        return Node("Name", tk.line, name=tk.v, decl=d, write=write)

    def suffixed(self) -> Node:
        tk = self.tok
        if tk.t == "name":
            self.next()
            e = self.name(tk)
        elif tk.t == "(":
            self.next()
            inner = self.expr()
            self.expect(")", "(", tk.line)
            e = Node("Paren", tk.line, e=inner)
        else:
            raise LuaSyntaxError(tk.line, f"unexpected symbol near '{tk.v}'")
        while True:
            self.span(e, tk.a)
            safe = bool(self.accept("?"))
            t = self.tok
            if t.t == ".":
                self.next()
                key = self.expect("name")
                e = Node("Index", key.line, obj=e, key=Node("Str", key.line, value=key.v), safe=safe, dot=True)
            elif t.t == "[":
                self.next()
                key = self.expr()
                self.expect("]")
                e = Node("Index", t.line, obj=e, key=key, safe=safe, dot=False)
            elif t.t == ":":
                self.next()
                key = self.expect("name")
                e = Node("Method", key.line, obj=e, name=key.v, args=self.args(), safe=safe)
            elif t.t in ("(", "string", "{", "hash"):
                e = Node("Call", e.line if e.k != "Call" else t.line, fn=e, args=self.args(), safe=safe)
            elif safe:
                raise LuaSyntaxError(t.line, f"expected suffixed expression after '?' near '{t.v}'")
            else:
                return e

    def args(self) -> list[Node]:
        tk = self.tok
        if tk.t == "string":
            self.next()
            return [self.span(Node("Str", tk.line, value=tk.v), tk.a)]
        if tk.t == "hash":
            self.next()
            return [self.span(Node("Hash", tk.line, value=tk.v), tk.a)]
        if tk.t == "{":
            return [self.span(self.table(), tk.a)]
        self.expect("(")
        out = [] if self.tok.t == ")" else self.exprlist()
        self.expect(")", "(", tk.line)
        return out

    def table(self) -> Node:
        line = self.expect("{").line
        items = []  # (key node | None, value node)
        while self.tok.t != "}":
            tk = self.tok
            if tk.t == "[":
                self.next()
                key = self.expr()
                self.expect("]")
                items.append((key, self.expr() if self.accept("=") else Node("True", tk.line)))
            elif tk.t == ".":
                self.next()
                nt = self.expect("name")
                items.append((Node("Str", nt.line, value=nt.v), self.expr() if self.accept("=") else Node("True", nt.line)))
            elif tk.t == "name" and self.toks[self.i + 1].t == "=":
                self.i += 2
                items.append((Node("Str", tk.line, value=tk.v), self.expr()))
            else:
                items.append((None, self.expr()))
            if not (self.accept(",") or self.accept(";")):
                break
        end = self.expect("}", "{", line).line
        return Node("Table", line, items=items, end=end)


def parse(src: str) -> Node:
    """Parse a whole file. Raises LuaSyntaxError with the line and a message close to the real compiler's."""
    try:
        return Parser(src).chunk()
    except RecursionError:
        raise LuaSyntaxError(0, "the file nests too deeply to analyse") from None


# ---- helpers over the tree -------------------------------------------------------------------------------------------------------------

_BLOCKS = {"Chunk": ("body",), "Func": ("body",), "While": ("cond", "body"), "Do": ("body",), "Repeat": ("body", "cond"),
           "NumFor": ("start", "stop", "step", "body"), "GenFor": ("values", "body"), "Function": ("target", "fn"),
           "LocalFunction": ("fn",), "Local": ("values", "table"), "Assign": ("targets", "values", "table"), "Compound": ("target", "value"),
           "CallStat": ("call",), "Return": ("values",), "Index": ("obj", "key"), "Call": ("fn", "args"), "Method": ("obj", "args"),
           "Bin": ("l", "r"), "Un": ("e",), "Paren": ("e",)}


def children(n: Node) -> Iterator[Node]:
    if n.k == "If":
        for cond, body in n.clauses:
            yield cond
            yield from body
        yield from n.orelse or ()
        return
    if n.k == "Table":
        for key, value in n.items:
            if key is not None:
                yield key
            yield value
        return
    for f in _BLOCKS.get(n.k, ()):
        v = getattr(n, f)
        if v is None:
            continue
        if isinstance(v, list):
            yield from v
        else:
            yield v


def walk(n: Node) -> Iterator[Node]:
    """The node and everything below it, parents first, in source order."""
    stack = [n]
    while stack:
        x = stack.pop()
        yield x
        stack.extend(reversed(list(children(x))))


def dotted(n: Node) -> str | None:
    """`a.b.c` for a chain of names and constant keys, else None."""
    parts = []
    while n.k == "Index":
        if n.key.k != "Str":
            return None
        parts.append(n.key.value)
        n = n.obj
    if n.k != "Name":
        return None
    parts.append(n.name)
    return ".".join(reversed(parts))


def callee(n: Node) -> str | None:
    """Name of what a Call or Method node calls: `RegisterNetEvent`, `lib.callback.register`, `exports.ox_lib:notify`."""
    if n.k == "Call":
        return dotted(n.fn)
    if n.k == "Method":
        base = dotted(n.obj)
        return f"{base}:{n.name}" if base else None
    return None


def constant(n: Node):
    """Python value of a literal expression (strings, numbers, booleans, nil, tables of those), else raises ValueError."""
    if n.k in ("Str", "Num"):
        return n.value
    if n.k == "Hash":
        from .util import joaat, signed32
        return signed32(joaat(n.value))
    if n.k in ("Nil", "True", "False"):
        return {"Nil": None, "True": True, "False": False}[n.k]
    if n.k == "Paren":
        return constant(n.e)
    if n.k == "Un" and n.op == "-":
        v = constant(n.e)
        if isinstance(v, (int, float)):
            return -v
    if n.k == "Bin" and n.op == "..":
        a, b = constant(n.l), constant(n.r)
        if isinstance(a, (str, int, float)) and isinstance(b, (str, int, float)):
            return f"{a}{b}"
    if n.k == "Table":
        arr, obj = [], {}
        for key, value in n.items:
            if key is None:
                arr.append(constant(value))
            else:
                obj[constant(key)] = constant(value)
        if obj:
            obj.update({i + 1: v for i, v in enumerate(arr)})
            return obj
        return arr
    raise ValueError("not a constant")
