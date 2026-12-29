"""Lua and JavaScript that compiles and still does not work: names, natives, yielding, loops, exports, cleanup."""
from __future__ import annotations

import re
from difflib import get_close_matches
from functools import cache

from .. import jslite, natives
from ..flow import Code
from ..flow_sides import LUA_GLOBALS, SIDE_GLOBALS, natives_named
from . import checker, rule

rule("NATIVE-SIDE", "error", "A native that does not exist on this side", "Client natives are nil on the server and the other way round.")
rule("LOOP-NO-WAIT", "error", "A loop that never yields", "Scripts share one thread with the game: the client freezes, the server hangs until the loop ends.")
rule("SERVER-FRAME-LOOP", "warning", "A server loop runs every tick", "A server tick is 50 ms and shared by all resources. Hardly anything on a server needs it: use an event, or a longer wait.")


def scripts_of(ctx):
    """(side, script) for every script the manifest starts, shared ones on both sides."""
    code = Code.of(ctx.run)
    for name in ("server", "client"):
        side = code.side(ctx.res, name)
        for s in side.listed:
            yield side, s


def once(ctx):
    """ctx.report that keeps a shared file from reporting twice."""
    seen = set()

    def report(id, s, line, message, fix="", level=None, **more):
        if (id, s.rel, line, message) not in seen:
            seen.add((id, s.rel, line, message))
            ctx.report(id, s.rel, line, message, fix, level, **more)
    return report


@cache
def near(name: str, side: str) -> str:
    letter = "s" if side == "server" else "c"
    pool = [n for n, rows in natives.index()["by_lua"].items() if any(letter in r["s"] for r in rows) and abs(len(n) - len(name)) < 4]
    hit = get_close_matches(name, [*pool, *LUA_GLOBALS, *SIDE_GLOBALS[side]], 1, 0.86)
    return hit[0] if hit else ""


def visible(n) -> set[str]:
    """The names of the locals, parameters and loop variables that can be used where a node stands."""
    out: set[str] = set()
    while (up := n.up) is not None:
        for d in (*getattr(up, "params", ()), *(getattr(up, "decls", ()) if up.k == "GenFor" else ()), *([up.decl] if up.k == "NumFor" else ())):
            out.add(d.name)
        blocks = [getattr(up, "body", None), getattr(up, "orelse", None), *(body for _, body in getattr(up, "clauses", ()))]
        for body in blocks:
            if isinstance(body, list) and any(x is n for x in body):
                for x in body:
                    if x is n:
                        break
                    out |= {d.name for d in x.decls} if x.k == "Local" else {x.name} if x.k == "LocalFunction" else set()
        n = up
    return out


# ---- JavaScript and TypeScript ---------------------------------------------------------------------------------------------------------

def minified(text: str) -> bool:
    return len(text) > 400_000 or max((len(x) for x in text.splitlines()), default=0) > 2000


def js_late_source(text: str) -> list[tuple[int, int]]:
    code = jslite.strip(text)
    out = []
    for m in re.finditer(r"\bonNet\s*\([^,]*,\s*async\b[^{]*\{", code):
        start = m.end() - 1
        body = code[start:jslite.closing(code, start)]
        wait = re.search(r"\bawait\b", body)
        if not wait or re.search(r"\b(?:const|let|var)\s+source\b|\(\s*source\b", body[:wait.start()]):
            continue
        late = re.search(r"(?<![.\w$])(?:global\.)?source\b(?!\s*[:=])", body[wait.start():])
        if late:
            out.append((jslite.line_of(code, start + wait.start() + late.start()), jslite.line_of(code, start + wait.start())))
    return out


@checker
def javascript(ctx):
    code = Code.of(ctx.run)
    for rel, sides, text in code.foreign(ctx.res):
        if not rel.endswith((".js", ".ts", ".mjs", ".cjs")) or minified(text) or len(sides) != 1 or "/node_modules/" in f"/{rel}":
            continue
        side = next(iter(sides))
        bare = jslite.strip(text)
        own = set(re.findall(r"\b(?:function|class|const|let|var|import)\s+([A-Z]\w*)", bare)) | set(re.findall(r"[{,]\s*([A-Z]\w*)\s*(?=[,}])", bare))
        for m in re.finditer(r"(?<![.\w$])(?<!function )(?<!new )([A-Z][A-Za-z0-9]{4,})\s*\(", bare):
            name = m[1]
            if name in own:
                continue
            rows = natives_named(name)
            if rows and not any(side[0] in r["s"] for r in rows):
                other = "client" if side == "server" else "server"
                ctx.report("NATIVE-SIDE", rel, jslite.line_of(bare, m.start()), f"{name} exists on the {other} only, and this file runs on the {side}",
                           f"call it in a {other} script and send what the {side} needs with an event")
        for m in re.finditer(r"\bwhile\s*\(\s*(?:true|1)\s*\)\s*\{", bare):
            body = bare[m.end() - 1:jslite.closing(bare, m.end() - 1)]
            if not re.search(r"\b(await|break|return|yield|throw)\b", body):
                ctx.report("LOOP-NO-WAIT", rel, jslite.line_of(bare, m.start()), f"this loop never awaits and freezes the {side}", "await new Promise((r) => setTimeout(r, 500))")
        if side == "server":
            for m in re.finditer(r"(?<![.\w$])setTick\s*\(", bare):
                body = bare[m.end() - 1:jslite.closing(bare, m.end() - 1)]
                if not re.search(r"\bawait\b|\bclearTick\b", body):
                    ctx.report("SERVER-FRAME-LOOP", rel, jslite.line_of(bare, m.start()), "setTick runs every server tick", "setInterval(..., 500)")
