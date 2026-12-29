"""The Lua side of a page: focus, callbacks and messages of the client script."""
from __future__ import annotations

import re

from .. import luaparse as lp
from ..flow import Code
from ..util import read_text
from . import checker, rule

rule(
    "NUI-NO-PAGE",
    "error",
    "The script uses a page that the manifest does not have",
    "Without ui_page there is no frame: SendNUIMessage goes nowhere and SetNuiFocus does nothing.",
)
rule(
    "NUI-FOCUS",
    "error",
    "The script takes the focus and never gives it back",
    "While the page has the focus the player cannot move or open the pause menu. Every way out needs SetNuiFocus(false, false), Escape included.",
)
rule(
    "NUI-ANSWER",
    "warning",
    "A callback of the page is never answered",
    "The page's fetch waits until cb gets exactly one value. cb() and cb(a, b) send nothing, and so does a way out of the function without cb.",
)
rule(
    "NUI-NAN",
    "warning",
    "A division can make the whole message disappear",
    "0/0 is NaN, and SendNUIMessage drops a message with NaN or infinity in it, without an error in the page.",
)
rule(
    "NUI-EARLY",
    "warning",
    "A message is sent before the page can listen",
    "The page loads later than the client script. Messages before that are lost, not queued.",
)
rule(
    "NUI-SPAM",
    "warning",
    "A message is sent in every frame",
    "Every message is encoded, sent to another process and drawn. Send when a value has changed, a HUD ten times a second at most.",
)
rule(
    "LOADSCREEN-END",
    "warning",
    "Nothing takes the loading screen away",
    "With loadscreen_manual_shutdown the screen stays until a client script calls ShutdownLoadingScreenNui.",
)
SEND = ("SendNUIMessage", "SendNuiMessage")


# ---- the client script -----------------------------------------------------------------------------------------------------------------

def _client(ctx):
    return [f for f in ctx.lua if "client" in f.sides and f.tree]


def _mentions(nodes, name: str) -> bool:
    return any(x.k == "Name" and x.name == name for n in nodes for x in lp.walk(n))


@checker
def without_page(ctx):
    if not ctx.res.manifest_path or ctx.manifest.values("ui_page"):
        return
    for f in _client(ctx):
        for n in f.calls(*SEND, "SetNuiFocus"):
            name = lp.callee(n)
            if name == "SetNuiFocus" and n.args and n.args[0].k == "False":
                continue
            ctx.report(
                "NUI-NO-PAGE",
                f.rel,
                n.line,
                f"{name}, but the manifest has no ui_page",
                "ui_page 'web/index.html'  -- in fxmanifest.lua, and the files of the page in files {}",
            )
            return


@checker
def focus(ctx):
    if not ctx.res.manifest_path or not ctx.manifest.values("ui_page"):
        return
    scripts = [
        ctx.res.path / f["rel"]
        for f in ctx.res.script_files("client", ctx.others)
        if f["owner"] == ctx.name and not f.get("missing") and not f["rel"].endswith(".lua")
    ]
    if any("SetNuiFocus" in read_text(p) for p in scripts if p.suffix == ".js"):
        return
    taken = None
    for f in _client(ctx):
        for n in f.calls("SetNuiFocus"):
            if not n.args or n.args[0].k != "True":
                return  # false, or a variable that can be false
            taken = taken or (f.rel, n.line)
    if taken:
        ctx.report(
            "NUI-FOCUS",
            *taken,
            "SetNuiFocus(true, ...) and nowhere SetNuiFocus(false, false)",
            "RegisterNUICallback('close', function(_, cb) SetNuiFocus(false, false) cb({}) end), called by the page on Escape and by its close button",
        )


def _unanswered(body: list, cb: str) -> lp.Node | None:
    """The first `return` that leaves without touching cb. Only plain guards at the top are judged."""
    for n in body:
        if n.k == "If":
            for cond, block in [*n.clauses, (None, n.orelse or [])]:
                if block and block[-1].k == "Return" and not _mentions([*block, *([cond] if cond else [])], cb):
                    return block[-1]
        if _mentions([n], cb):
            return None
        if n.k == "Return":
            return n
    return None


@checker
def answers(ctx):
    for f in _client(ctx):
        for n in f.calls("RegisterNUICallback", "RegisterNuiCallback"):
            if len(n.args) < 2 or n.args[1].k != "Func":
                continue
            name, fn = lp.dotted(n.args[0]) or getattr(n.args[0], "value", "?"), n.args[1]
            if fn.vararg:
                continue
            cb = fn.params[1].name if len(fn.params) > 1 else ""
            if not cb or not _mentions(fn.body, cb):
                ctx.report(
                    "NUI-ANSWER",
                    f.rel,
                    n.line,
                    f"the callback '{name}' never calls cb: the page waits forever",
                    f"{cb or 'cb'}({{}})  -- as the first line, or with the answer at the end",
                    edit=_answers(f, fn, cb), safe=True,
                )
                continue
            for c in (x for b in fn.body for x in lp.walk(b) if x.k == "Call" and x.fn.k == "Name" and x.fn.name == cb):
                if not c.args:
                    ctx.report("NUI-ANSWER", f.rel, c.line, f"{cb}() without a value is not sent: the fetch for '{name}' never ends", f"{cb}({{}})",
                               edit=[{"file": f.rel, "a": c.a, "b": c.b, "new": f"{cb}({{}})"}], safe=True)
                elif len(c.args) > 1:
                    ctx.report(
                        "NUI-ANSWER",
                        f.rel,
                        c.line,
                        f"{cb} takes one value; with {len(c.args)} the fetch for '{name}' never ends",
                        f"{cb}({{ first, second }})",
                    )
            way = _unanswered(fn.body, cb)
            if way:
                ctx.report("NUI-ANSWER", f.rel, way.line, f"this way out of '{name}' does not call {cb}: the page waits forever", f"return {cb}({{}})", safe=True,
                           edit=[{"file": f.rel, "a": way.a, "b": way.b, "new": f"return {cb}({{}})"}] if not way.values else None)


def _answers(f, fn, cb: str) -> list | None:
    """The callback with cb({}) as its first line, and with the parameter for it."""
    head = re.match(r"function\s*\(([^)]*)\)", f.text[fn.a:fn.b])
    if not head:
        return None
    out = []
    if not cb:
        given = head[1].strip() or "_"
        out.append({"file": f.rel, "a": fn.a, "b": fn.a + head.end(), "new": f"function({given}, cb)"})
    at = fn.a + head.end()
    blanks = re.match(r"\s*", f.text[at:])[0]
    return [*out, {"file": f.rel, "a": at, "b": at, "new": (blanks if fn.body and "\n" in blanks else " ") + f"{cb or 'cb'}({{}})"}]


def _guarded(ctx, s, n: lp.Node, depth: int = 0) -> bool:
    """The divisor cannot be zero: a number, a setting, something with a limit or a fallback, or a value that was compared before."""
    if n.k == "Paren":
        return _guarded(ctx, s, n.e, depth)
    if n.k == "Num":
        return n.value != 0
    if n.k == "Bin" and n.op == "or":
        return _guarded(ctx, s, n.r, depth)
    if n.k == "Bin" and n.op in ("*", "+", "-", "/"):
        return _guarded(ctx, s, n.l, depth) and _guarded(ctx, s, n.r, depth)
    if n.k == "Call":
        return (
            lp.callee(n) == "math.max"
            or lp.callee(n) in ("tonumber", "math.floor", "math.ceil")
            and bool(n.args)
            and _guarded(ctx, s, n.args[0], depth)
        )
    if n.k == "Name" and _compared(s, n):
        return True
    if n.k == "Name" and n.decl and n.decl.kind == "local" and n.decl.value is not None and depth < 4:
        later = [v for x in s.nodes if x.k == "Assign" for t, v in zip(x.targets, x.values) if t.k == "Name" and t.decl is n.decl]
        return all(_guarded(ctx, s, v, depth + 1) for v in [n.decl.value, *later])
    if n.k in ("Name", "Index"):
        value = _setting(ctx, n)
        return value if value is not None else bool(re.match(r"(?i)\w*(config|cfg|settings?|options?)\b", lp.dotted(n) or ""))
    return False


def _setting(ctx, n) -> bool | None:
    """Whether a value written in the scripts of the resource is a number other than zero; None when none is."""
    name = lp.dotted(n)
    if "_numbers" not in ctx.__dict__:
        ctx._numbers = {}
        for f in ctx.lua:
            for x in f.walk("Assign", "Local"):
                for t, v in zip(x.targets if x.k == "Assign" else x.decls, x.values):
                    _numbers(ctx._numbers, t.name if x.k == "Local" else lp.dotted(t), v)
    return ctx._numbers.get(name)


def _numbers(out: dict, name: str | None, v: lp.Node) -> None:
    if name and v.k == "Num":
        out[name] = out.get(name, True) and v.value != 0
    elif name and v.k == "Table":
        for key, x in v.items:
            if key is not None and key.k == "Str":
                _numbers(out, f"{name}.{key.value}", x)


def _compared(s, n) -> bool:
    """`if count > 0 then` around it, or `if count == 0 then return end` above it."""
    return any(x.k == "If" and x.a <= n.a and x.owner is n.owner and (n.a < x.b or x.clauses[0][1][-1:] and x.clauses[0][1][-1].k == "Return")
               and any(y.k == "Name" and y.name == n.name and y.decl is n.decl for cond, _ in x.clauses for y in lp.walk(cond)) for x in s.nodes)


@checker
def numbers(ctx):
    for f in _client(ctx):
        s = Code.of(ctx.run).script(f)
        for n in f.calls(*SEND):
            for arg in n.args:
                nodes = list(lp.walk(arg))
                if any(x.k == "Bin" and x.op in ("and", ">", "~=", "<", ">=", "<=", "==") for x in nodes) or arg.k == "Func":
                    continue  # the value is checked in the same expression
                for x in nodes:
                    if x.k == "Bin" and x.op == "/" and not _guarded(ctx, s, x.r):
                        divisor = f.text[x.r.a : x.r.b]
                        ctx.report(
                            "NUI-NAN",
                            f.rel,
                            x.line,
                            f"when `{divisor[:40]}` is 0, the value is NaN and the page never gets this message",
                            f"{divisor[:40]} > 0 and {f.text[x.a : x.b][:60]} or 0",
                        )


def _waits(n: lp.Node) -> bool:
    return any(x.k in ("Call", "Method") and re.search(r"(^|\.)(Wait|Await|await)$|^promise|:await$", lp.callee(x) or "") for x in lp.walk(n))


@checker
def timing(ctx):
    pages = bool(ctx.res.manifest_path and ctx.manifest.values("ui_page"))
    for f in _client(ctx) if pages else ():
        for n in f.tree.body:
            call = n.call if n.k == "CallStat" else None
            name = lp.callee(call) if call else None
            if name in SEND:
                ctx.report(
                    "NUI-EARLY",
                    f.rel,
                    n.line,
                    "sent while the script loads: the page is not there yet",
                    "RegisterNUICallback('ready', function(_, cb) cb({}) SendNUIMessage(...) end), and let the page post `ready` when it listens",
                )
            elif name in ("CreateThread", "Citizen.CreateThread") and call.args and call.args[0].k == "Func":
                for x in call.args[0].body:
                    if x.k in ("While", "Repeat", "NumFor", "GenFor", "If") or _waits(x):
                        break
                    if x.k == "CallStat" and lp.callee(x.call) in SEND:
                        ctx.report(
                            "NUI-EARLY",
                            f.rel,
                            x.line,
                            "sent when the script starts: the page is not there yet",
                            "wait for a `ready` callback of the page",
                        )
        for loop in f.walk("While", "Repeat"):
            direct = [x.call for x in loop.body if x.k == "CallStat"]
            fast = [c for c in direct if lp.callee(c) in ("Wait", "Citizen.Wait") and (not c.args or c.args[0].k == "Num" and c.args[0].value < 10)]
            for c in direct if fast else ():
                if lp.callee(c) in SEND and not _moves_each_frame(loop):
                    ends = loop.cond.k not in ("True", "False") or any(x.k in ("Break", "Return") for x in lp.walk(loop))
                    ctx.report(
                        "NUI-SPAM",
                        f.rel,
                        c.line,
                        "SendNUIMessage in every frame, changed or not",
                        "keep the last value, send when it differs, and Wait(100)",
                        "info" if ends else None,
                    )


def _moves_each_frame(loop: lp.Node) -> bool:
    """The loop works out places on the screen that follow the camera, or runs a game the player steers."""
    return any(
        x.k == "Call" and re.match(r"GetScreenCoordFromWorldCoord|World3dToScreen2d|(Is|Get)(Disabled)?Control", lp.callee(x) or "")
        for x in lp.walk(loop)
    )


@checker
def loading_screen(ctx):
    m = ctx.manifest if ctx.res.manifest_path else None
    if not m or not m.values("loadscreen") or (m.first("loadscreen_manual_shutdown") or "").lower() not in ("yes", "true"):
        return
    for res in {ctx.name: ctx.res, **ctx.others}.values():
        if any(
            "ShutdownLoadingScreenNui" in read_text(res.path / f)
            for f in res.files
            if f.endswith((".lua", ".js", ".ts")) and "client" in f"{f} {' '.join(res.manifest.values('client_script')) if res.manifest_path else ''}"
        ):
            return
    line = m.meta["loadscreen_manual_shutdown"][0].line
    ctx.report(
        "LOADSCREEN-END",
        ctx.res.manifest_path.name,
        line,
        "no script here calls ShutdownLoadingScreenNui; without a framework that does, the screen stays forever",
        "AddEventHandler('playerSpawned', function() ShutdownLoadingScreenNui() end)  -- in a client script",
    )
