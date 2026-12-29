"""Keys that reach the players: in files they download, and in values the server sends them. What a key looks like: leaks.py.

The value itself is never part of a finding.
"""
from __future__ import annotations

import re

from .. import luaparse as lp
from ..flow import Code
from ..flow_scripts import function_of, key_of, names_called
from ..leaks import KEY_NAME, find, is_key, named
from ..util import read_text
from . import checker, rule

rule("SECRET-SENT", "error", "The server sends a key to a client",
     "The player's game keeps every event and callback answer it gets, and a cheat menu shows them. "
     "With the key anybody uploads, posts or pays in the owner's name.")
rule("SECRET-IN-SOURCE", "info", "A key stands in a server script",
     "Players do not get the file, but everybody who gets the resource does: in the shop, in a repository, from a helper. "
     "A convar in secrets.cfg stays behind.")

READ = (".lua", ".js", ".mjs", ".ts", ".json", ".html", ".cfg", ".txt", ".yml", ".env")
KEEP = ("keep it on the server: `set some_key ...` in secrets.cfg and GetConvar in a server script. "
        "Let the server make the request, or hand out a one-time upload link")
KNOWN = KEEP + ". Replace this one: it is known"
SENDS = {"TriggerClientEvent": 2, "TriggerLatentClientEvent": 3, "lib.callback": 3, "lib.callback.await": 2, "exports.ox_lib.callback": 3}
CONVAR = re.compile(r"""GetConvar\(\s*["'`]([^"'`]+)["'`]""")
EMPTY = re.compile(r"(?i)^$|change|your|webhook_?here|^https://discord(?:app)?\.com/api/webhooks/?$")
FILLED_IN_LATER = re.compile(r"(?i)api_?key|secret|webhook")
LEFT_OPEN = re.compile(r"""(?i)(?:key|token|secret|webhook|authorization)\w*["'\]]{0,2}\s*[=:]\s*["'](?:["']|https://discord|change|your|webhook)""")
UPLOADS = re.compile(r"requestScreenshotUpload|\bAuthorization\b")
ADDRESS = re.compile(r"(?i)^(?:url|uri|endpoint|host|api|service|provider)$")  # `Key = ''` beside one of these is no keyboard key


def _line(text: str, at: int) -> int:
    return text.count("\n", 0, at) + 1


@checker
def keys_in_files(ctx):
    seen = ctx.res.client_files()
    for rel in sorted(seen):
        path = ctx.res.path / rel
        if not rel.endswith(READ) or path.stat().st_size > 6_000_000:
            continue
        text = read_text(path)
        shapes = list(find(text))
        for what, at in shapes:
            ctx.report("SECRET", rel, _line(text, at), f"{what} is sent to every player", "move it to a server script and replace the leaked value")
        taken = {_line(text, at) for _, at in shapes}
        rows = [(name, _line(text, at)) for name, at in named(text) if _line(text, at) not in taken]
        if rows:
            name, line = rows[0]
            more = f", and {len(rows) - 1} more in this file: line {', '.join(str(x) for _, x in rows[1:6])}" if len(rows) > 1 else ""
            ctx.report("SECRET", rel, line, f"`{name}` holds a key, and every player finds it in the client cache{more}", KNOWN)


@checker
def keys_on_the_server(ctx):
    seen, rows, worth = ctx.res.client_files(), [], False
    code = Code.of(ctx.run)
    lua = [f for f in ctx.lua if f.rel not in seen and not f.escrowed]
    js = [(rel, text) for rel, sides, text in code.foreign(ctx.res) if rel not in seen and not rel.endswith(".cs")]
    for rel, text in [*((f.rel, f.text) for f in lua), *js]:
        rows += [(name, rel, _line(text, at)) for name, at in named(text)]
        worth = worth or any(KEY_NAME.search(m[1]) for m in CONVAR.finditer(text)) or bool(LEFT_OPEN.search(text))
    if rows:
        name, rel, line = rows[0]
        more = f", and {len(rows) - 1} more: {', '.join(f'{r}:{x}' for _, r, x in rows[1:5])}" if len(rows) > 1 else ""
        ctx.report("SECRET-IN-SOURCE", rel, line, f"`{name}` holds a key in the source{more}",
                   f"local key = GetConvar('{ctx.res.name}_key', '')  -- and `set {ctx.res.name}_key ...` in secrets.cfg")
    if rows or worth:
        _sent(ctx, code, seen)
        for rel, text in js:
            _sent_js(ctx, rel, text)


class _Keys:
    """Which expression of a server script carries a key: (its name, whether the value is only a gap to fill in)."""

    def __init__(self, seen: set[str], uploads: bool):
        self.seen, self.uploads = seen, uploads  # files the players have anyway: reported there; a client script sends pictures somewhere
        self.texts: dict[int, dict[tuple, list]] = {}  # id(script) -> key -> texts assigned to it: `Config.Upload.Key = '...'`

    def _texts(self, script) -> dict[tuple, list]:
        if id(script) not in self.texts:
            out = self.texts[id(script)] = {}
            for n in script.nodes:
                if n.k == "Local":
                    pairs = [(("d", id(d)), v) for d, v in zip(n.decls, n.values)]
                elif n.k == "Assign":
                    pairs = [(key_of(t), v) for t, v in zip(n.targets, n.values)]
                else:
                    continue
                for key, v in pairs:
                    if key and v.k == "Str":
                        out.setdefault(key, []).append((v, script))
        return self.texts[id(script)]

    def _behind(self, home, key: tuple, script) -> list:
        """[(what was assigned to the key, its script)]"""
        scripts = {id(s): s for s in [*home.all_scripts, script]}.values()
        rows = [*home._kept[1].get(key, ()), *(x for s in scripts for x in self._texts(s).get(key, ()))]
        for v, s in home._kept[1].get(key[:-1], ()) if len(key) > 2 else ():
            rows += [(x, s) for k, x in v.items if k is not None and k.k == "Str" and k.value == key[-1] and x.k == "Str"] if v.k == "Table" else []
        return rows

    def _inside(self, home, key: tuple) -> list:
        """The same for everything below a table: `Config.Upload.Key = '...'` belongs to `Config`."""
        size, out = len(key), []
        for kept in (home._kept[1], *map(self._texts, home.all_scripts)):
            for k, rows in kept.items():
                if len(k) > size and k[:size] == key:
                    out += [(k[-1], v, s) for v, s in rows if v.k in ("Str", "Call")]
        return out

    def _gap(self, name: str, v: lp.Node) -> bool:
        """An empty place for a key: called one, or called `Key` next to an address or in a resource whose client uploads something."""
        if not EMPTY.search(v.value):
            return False
        if FILLED_IN_LATER.search(name):
            return True
        if not re.search(r"(?i)key$|token$|^authorization$", name):
            return False
        table = getattr(v, "up", None)
        beside = table.items if table is not None and table.k == "Table" else ()
        return self.uploads or any(k is not None and k.k == "Str" and ADDRESS.match(k.value) for k, _ in beside)

    def value(self, name: str, v: lp.Node, script, side, depth: int):
        if v.k == "Str":
            if script.rel in self.seen:
                return None
            if is_key(name, v.value):
                return name, False
            return (name, True) if self._gap(name, v) else None
        if v.k == "Table":
            return self.table(v, script, side, depth)
        return self.behind(v, script, side, depth + 1)

    def table(self, t: lp.Node, script, side, depth: int):
        for k, v in t.items:
            hit = self.value(str(k.value) if k is not None and k.k == "Str" else "", v, script, side, depth)
            if hit:
                return hit
        return None

    def behind(self, n: lp.Node, script, side, depth: int = 0):
        if depth > 7:
            return None
        if n.k == "Paren":
            return self.behind(n.e, script, side, depth)
        if n.k == "Table":
            return self.table(n, script, side, depth)
        if n.k == "Bin" and n.op in ("..", "or", "and"):
            return (self.behind(n.l, script, side, depth + 1) if n.op != "and" else None) or self.behind(n.r, script, side, depth + 1)
        if n.k == "Call":
            name = names_called(n)
            if name == "GetConvar":
                title = n.args[0].value if n.args and n.args[0].k == "Str" else ""
                return (title, False) if KEY_NAME.search(title) else None
            if name == "json.encode" and n.args:
                return self.behind(n.args[0], script, side, depth + 1)
            for fn, there, home in side.reach(function_of(n), script)[:3]:
                for r in there.returns.get(id(fn), ()):
                    if hit := self.behind(r.values[0], there, home, depth + 2):
                        return hit
            return None
        if n.k not in ("Name", "Index"):
            return None
        at = side.place(n, script)
        if not at:
            return None
        home, key = at
        name = str(key[-1]) if len(key) > 2 or key[0] == "g" else n.name if n.k == "Name" else ""
        rows = self._behind(home, key, script)
        for v, s in rows:
            if v is not n and (hit := self.value(name, v, s, home, depth)):
                return hit
        for name, v, s in self._inside(home, key):
            if hit := self.value(str(name), v, s, home, depth + 1):
                return hit
        return None


def _sent(ctx, code: Code, seen: set[str]) -> None:
    side = code.side(ctx.res, "server")
    keys, done = _Keys(seen, any(f.rel in seen and UPLOADS.search(f.text) for f in ctx.lua)), set()

    def look(values, script, line: int, how: str) -> None:
        for v in values:
            hit = keys.behind(v, script, side)
            if hit and (script.rel, line) not in done:
                done.add((script.rel, line))
                name, gap = hit
                if gap:
                    ctx.report("SECRET-SENT", script.rel, line,
                               f"{how} sends `{name}` to a client: every player can read it as soon as the owner fills it in", KEEP, "warning")
                else:
                    ctx.report("SECRET-SENT", script.rel, line, f"{how} sends the key in `{name}` to a client", KNOWN)

    for s in side.scripts:
        for c in s.calls:
            name = names_called(c)
            if name in SENDS:
                look(c.args[SENDS[name]:], s, c.line, name)
            elif c.k == "Method" and c.name == "set" and len(c.args) > 2 and c.args[2].k == "True":
                if c.obj.k == "Index" and c.obj.key.k == "Str" and c.obj.key.value == "state" or lp.dotted(c.obj) == "GlobalState":
                    look(c.args[1:2], s, c.line, "a replicated state")
        for n in s.f.walk("Assign"):
            for t, v in zip(n.targets, n.values):
                if t.k == "Index" and lp.dotted(t.obj) == "GlobalState":
                    look([v], s, n.line, "GlobalState")
    for e in code.entries(ctx.res):
        if e.kind != "callback" or e.side != "server" or e.fn is None or e.script is None or e.script.res is not ctx.res:
            continue
        for r in e.script.returns.get(id(e.fn), ()):
            look(r.values, e.script, r.line, f"the callback '{e.name}'")
        for c in e.script.calls:
            if c.k == "Call" and c.fn.k == "Name" and c.fn.decl in e.fn.params:
                look(c.args, e.script, c.line, f"the callback '{e.name}'")


def _sent_js(ctx, rel: str, text: str) -> None:
    held = {name for name, _ in named(text)}
    held |= {m[1] for m in re.finditer(r"""\b(\w+)\s*[=:]\s*GetConvar\(\s*["'`]([^"'`]+)["'`]""", text) if KEY_NAME.search(m[2])}
    if not held:
        return
    word = re.compile(rf"(?<![\w'\"`])(?:{'|'.join(map(re.escape, sorted(held)))})\b(?!\s*:)")
    for m in re.finditer(r"\b(?:emitNet|TriggerClientEvent|TriggerLatentClientEvent)\s*\(([^;]{0,600}?)\)\s*(?:;|\n|\}|$)", text):
        if hit := word.search(m[1]):
            ctx.report("SECRET-SENT", rel, _line(text, m.start()), f"emitNet sends the key in `{hit[0]}` to a client", KNOWN)
