"""Hot-loop, broadcast and NUI performance rules."""
from __future__ import annotations

import re

from .. import luaparse as lp
from ..util import read_text
from . import checker, rule

rule(
    "PERF-LOOP-NATIVE",
    "warning",
    "Expensive native called in a tight loop",
    "Calling GetDistanceBetweenCoords inside a frame loop is slower than `#(a - b)` vector math; calling PlayerPedId() or "
    "GetGamePool() inside a nested for-loop inside a Wait(0) frame loop wastes CPU every frame on every item.",
)
rule(
    "PERF-LOOP-EXPORT",
    "warning",
    "Cross-resource export called unconditionally every frame",
    "Every exports.resource:fn(...) call marshals across resource boundaries. Inside a Wait(0) loop, cache the value "
    "locally and refresh it on change or on a slower timer.",
)
rule(
    "PERF-BROADCAST-LOOP",
    "info",
    "TriggerClientEvent(..., -1, ...) called inside a loop",
    "One message per item goes to every player. A list that is sent often should go out as one message after the loop. "
    "A warning when the loop runs every frame, a note otherwise; loops that wait between rounds are left alone.",
)
rule(
    "PERF-NUI-BACKDROP",
    "info",
    "CSS backdrop-filter blur in NUI stylesheet",
    "Full-screen or animated backdrop-filter blur is GPU-heavy in FiveM's CEF overlay. Prefer a translucent solid "
    "background or gate blur behind a low-FX option.",
)

HEAVY_INNER = {"PlayerPedId", "GetGamePool"}
WAIT_CALLS = {"Wait", "Citizen.Wait"}
BACKDROP = re.compile(r"(?<![\w-])backdrop-filter\s*:\s*blur\s*\(", re.I)
LIBRARY = re.compile(r"(^|/)(jquery|vue|react|bootstrap|tailwind|swiper|quill|leaflet)[\w.-]*\.css$|\.min\.css$", re.I)


def _inner_loop(node):
    """The loop a node runs in, within its own function."""
    cur = node.up
    while cur is not None and cur.k != "Func":
        if cur.k in ("While", "Repeat", "NumFor", "GenFor"):
            return cur
        cur = cur.up
    return None


def _waits(loop) -> bool:
    return any(n.k == "Call" and lp.callee(n) in WAIT_CALLS and _inner_loop(n) is loop for n in lp.walk(loop))


def _has_fast_wait(loop) -> bool:
    """The loop itself runs every frame: a Wait in an inner loop, or in one branch of several, does not make it so."""
    for n in lp.walk(loop):
        if n.owner is not loop.owner or _inner_loop(n) is not loop or _branched_inside(n, loop):
            continue
        if n.k == "Call" and lp.callee(n) in WAIT_CALLS:
            if not n.args:
                return True
            if n.args[0].k == "Num" and n.args[0].value <= 5:
                return True
    return False


def _in_inner_for(node, outer_while) -> bool:
    cur = node.up
    while cur is not None and cur is not outer_while:
        if cur.k in ("NumFor", "GenFor"):
            return True
        if cur.k == "Func":
            return False
        cur = cur.up
    return False


def _branched_inside(node, loop) -> bool:
    cur = node.up
    while cur is not None and cur is not loop:
        if cur.k in ("If", "NumFor", "GenFor", "While", "Repeat") or (cur.k == "Bin" and cur.op in ("and", "or")):
            return True
        cur = cur.up
    return False


def _is_export_call(node) -> bool:
    if node.k == "Method":
        return (
            node.obj.k == "Index"
            and node.obj.obj.k == "Name"
            and node.obj.obj.name == "exports"
            and not node.obj.obj.decl
        )
    if node.k == "Call" and node.fn.k == "Index" and node.fn.obj.k == "Index":
        base = node.fn.obj.obj
        return base.k == "Name" and base.name == "exports" and not base.decl
    return False


@checker
def perf_lua(ctx):
    for f in ctx.lua:
        if not f.tree:
            continue
        is_client = "client" in f.sides
        is_server = "server" in f.sides
        if is_client:
            for loop in f.walk("While", "Repeat"):
                endless = (loop.k == "While" and loop.cond.k == "True") or (loop.k == "Repeat" and loop.cond.k == "False")
                if not endless or not _has_fast_wait(loop):
                    continue
                for n in lp.walk(loop):
                    if n.owner is not loop.owner:
                        continue
                    if n.k == "Call":
                        cname = lp.callee(n)
                        if cname == "GetDistanceBetweenCoords":
                            ctx.report(
                                "PERF-LOOP-NATIVE",
                                f.rel,
                                n.line,
                                "GetDistanceBetweenCoords inside a frame loop",
                                "use vector subtraction: #(a - b)",
                            )
                        elif cname in HEAVY_INNER and _in_inner_for(n, loop):
                            ctx.report(
                                "PERF-LOOP-NATIVE",
                                f.rel,
                                n.line,
                                f"{cname}() called inside a nested for-loop in a frame loop",
                                f"cache `local val = {cname}()` before the inner loop",
                            )
                    if _is_export_call(n) and not _branched_inside(n, loop):
                        ctx.report(
                            "PERF-LOOP-EXPORT",
                            f.rel,
                            n.line,
                            "cross-resource export called unconditionally every frame",
                            "cache the result locally and refresh via event or slower Wait()",
                        )
        if is_server:
            for loop in f.walk("NumFor", "GenFor", "While", "Repeat"):
                for n in lp.walk(loop):
                    if n.owner is not loop.owner:
                        continue
                    if n.k == "Call" and lp.callee(n) == "TriggerClientEvent" and len(n.args) >= 2:
                        tgt = n.args[1]
                        if tgt.k == "Un" and tgt.op == "-" and tgt.e.k == "Num" and tgt.e.value == 1:
                            if _inner_loop(n) is not loop:
                                continue  # reported at the loop it runs in
                            fast = _has_fast_wait(loop)
                            if not fast and (loop.k in ("While", "Repeat") or _waits(loop)):
                                continue  # a timer: one message per round is what it is for
                            ctx.report(
                                "PERF-BROADCAST-LOOP",
                                f.rel,
                                n.line,
                                "TriggerClientEvent(..., -1, ...) inside a loop sends to all players on every iteration",
                                "batch updates and send once after the loop, or pass the single target player id",
                                "warning" if fast else "info",
                            )


@checker
def perf_nui(ctx):
    if not ctx.res.manifest_path or not ctx.manifest.values("ui_page"):
        return
    for rel in ctx.res.files:
        if not rel.lower().endswith((".css", ".html", ".htm")) or LIBRARY.search(rel):
            continue
        p = ctx.res.path / rel
        if p.stat().st_size > 512_000:
            continue
        text = read_text(p)
        m = BACKDROP.search(text)
        if m:
            line = text.count("\n", 0, m.start()) + 1
            ctx.report(
                "PERF-NUI-BACKDROP",
                rel,
                line,
                "backdrop-filter: blur(...) in NUI can cost noticeable GPU time in FiveM CEF",
                "use a translucent solid background rgba(...) or gate blur behind a low-FX setting",
            )
