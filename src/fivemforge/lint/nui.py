"""Rules about pages: what the client script does with the page, and what the page itself can do inside the game.

The facts come from nui-resources, nui-core and loading-screens-five of the FiveM source, or were measured in both browser versions.
"""

from __future__ import annotations

import posixpath
import re
from functools import cached_property

from .. import luaparse as lp
from ..flow import Code
from ..jshtml import ESCAPES, Page
from ..repair import at_end
from ..util import read_text
from . import checker, rule
from .manifest import built, how_built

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
    "NUI-FILE",
    "error",
    "The page asks for a file the client does not have",
    "Only what files{}, ui_page and the script lines of the manifest name is downloaded; everything else is a 404 in the page.",
)
rule(
    "FONT-WOFF2",
    "error",
    "A WOFF2 font file does not match its own length",
    "The browser's OTS refuses it ('Failed to decode downloaded font', 'OTS parsing error: Failed to convert WOFF 2.0 font to SFNT'), and the page falls back to another font or loses its icons. The file was copied or downloaded in text mode or cut short: copy it again in binary mode; padding bytes do not repair it.",
)
rule(
    "NUI-BASE",
    "error",
    "The page asks for its files at the wrong place",
    "A leading / means the root of the resource, not the folder of the page. Build tools write such paths unless told otherwise.",
)
rule(
    "NUI-HTTP",
    "error",
    "http:// is blocked in the page",
    "With fx_version 'cerulean' the page runs on https, and the browser blocks requests to http as mixed content.",
)
rule(
    "NUI-REMOTE",
    "warning",
    "The page loads code from the internet",
    "It fails when the other site is slow, gone or blocked, it tells that site who plays, and whoever changes the file there runs code on every player's page.",
)
rule(
    "NUI-CROSS",
    "warning",
    "The page calls a callback of another resource",
    "On Enhanced only the page of a resource may call its callbacks, unless its manifest says nui_callback_strict_mode 'false'.",
)
rule(
    "NUI-HTML",
    "warning",
    "The page builds HTML from values",
    "A player who calls themselves <img src=x onerror=...> runs code in the page of everybody who sees the name.",
)
rule(
    "NUI-DIALOG",
    "warning",
    "alert, confirm and prompt do nothing in the game",
    "The frame of a page may not open them: alert returns at once, confirm is always false, prompt always null.",
)
rule(
    "NUI-STORAGE",
    "warning",
    "The page keeps something of value in localStorage",
    "The player can edit it, and every server with a resource of this name reads the same storage. It is good for a volume or a window position, nothing else.",
)
rule(
    "NUI-OLD-CHROME",
    "warning",
    "The page uses something the browser of the Enhanced client does not know",
    "FiveM for GTAV Enhanced runs Chromium 103 (June 2022), Legacy runs Chromium 144.",
)
rule(
    "LOADSCREEN-END",
    "warning",
    "Nothing takes the loading screen away",
    "With loadscreen_manual_shutdown the screen stays until a client script calls ShutdownLoadingScreenNui.",
)

PAGE_TYPES = (".html", ".htm", ".js", ".mjs", ".css")
SOURCE_TYPES = (".tsx", ".jsx", ".ts", ".vue", ".svelte")
LIBRARY = re.compile(
    r"(^|/)(jquery|vue|react|bootstrap|howler|moment|chart|sweetalert|three|gsap|anime|popper|axios|lodash|toastr|swiper|quill)[\w.-]*\.js$|\.min\.(js|css)$",
    re.I,
)
SEND = ("SendNUIMessage", "SendNuiMessage")


# ---- the client script -------------------------------------------------------------------------------------------------------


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


# ---- the page ----------------------------------------------------------------------------------------------------------------

_COMMENT = re.compile(r"""("(?:\\.|[^"\\\n])*"|'(?:\\.|[^'\\\n])*'|`(?:\\.|[^`\\])*`)|/\*.*?\*/|(?<![:\\])//[^\n]*|<!--.*?-->""", re.S)


class PageFile:
    def __init__(self, res, rel: str):
        self.rel, self.kind = rel, posixpath.splitext(rel)[1].lower()
        raw = read_text(res.path / rel)
        self.built = bool(LIBRARY.search(rel)) or len(raw) / (raw.count("\n") + 1) > 300
        self.raw = raw

    @cached_property
    def text(self) -> str:
        """Without comments, every character still at its place."""
        return _COMMENT.sub(lambda m: m[0] if m[1] else re.sub(r"[^\n]", " ", m[0]), self.raw)

    def line(self, at: int) -> int:
        return self.raw.count("\n", 0, at) + 1


def _pages(ctx) -> list[tuple[str, str]]:
    """(manifest key, file) of the pages that are part of the resource."""
    if not ctx.res.manifest_path:
        return []
    out = []
    for key in ("ui_page", "loadscreen"):
        page = (ctx.manifest.first(key) or "").split("?")[0].split("#")[0].replace("\\", "/").removeprefix("./").lstrip("/")
        if page and "://" not in page and page in ctx.res.files:
            out.append((key, page))
    return out


def _web(ctx) -> list[PageFile]:
    """The files of the pages: what clients get next to them, and the sources of a built page."""
    if "_web" not in ctx.__dict__:
        out, res = [], ctx.res
        pages = _pages(ctx)
        scripts = {f["rel"] for side in ("client", "server") for f in res.script_files(side, ctx.others)} if pages else set()
        folders = {posixpath.dirname(p) for _, p in pages}
        roots = (
            {f.rsplit("/", 1)[0] for f in res.files if f.endswith("/package.json")} | ({""} if "package.json" in res.files else set())
            if pages
            else set()
        )
        have = res.client_files() if pages else set()
        for f in res.files if pages else ():
            kind = posixpath.splitext(f)[1].lower()
            beside = any(not d or f.startswith(f"{d}/") for d in folders)
            source = kind in SOURCE_TYPES and any(f.startswith(f"{r}/src/" if r else "src/") for r in roots)
            if f not in scripts and (kind in PAGE_TYPES and f in have and beside or source) and (res.path / f).stat().st_size < 3_000_000:
                out.append(PageFile(res, f))
        ctx._web = out
    return ctx._web


_TAG = re.compile(r"<(script|link|img|audio|video|source|image)\b([^>]*)>", re.I)
_REF = re.compile(r"""(?<![\w:.@-])(src|href|poster)\s*=\s*(?:"([^"]*)"|'([^']*)')""", re.I)
_URL = re.compile(r"""url\(\s*(?:"([^"]*)"|'([^']*)'|([^"')\s]+))\s*\)|@import\s+["']([^"']+)["']""")
_IMPORT = re.compile(r"""(?:import|export)\b[^;"'`(]*?["'](\.{1,2}/[^"']+)["']|import\(\s*["'](\.{1,2}/[^"']+)["']\s*\)""")


def _imports(text: str):
    """import and export of a script with the file they name. Searched by the word: a bundle has megabytes without one."""
    for word in ("import", "export"):
        at = text.find(word)
        while at >= 0:
            m = _IMPORT.match(text, at)
            if m and (m[2] and not text[at - 1:at].isalnum() or m[1] and (text[max(0, at - 200):at].rstrip(" \t\r")[-1:] or "\n") in ";}\n"):
                yield m
            at = text.find(word, at + 6)


def _references(f: PageFile):
    """(position, address, needed) of the files a page file names; needed: the page does not work without it."""
    if f.kind in (".html", ".htm"):
        for tag in _TAG.finditer(f.text):
            if tag[1].lower() == "link" and not re.search(r"rel\s*=\s*[\"']?(stylesheet|modulepreload)", tag[2], re.I):
                continue
            for ref in _REF.finditer(tag[2]):
                yield tag.start(2) + ref.start(), ref[2] if ref[2] is not None else ref[3], tag[1].lower() in ("script", "link")
        for style in re.finditer(r"<style[^>]*>(.*?)</style>", f.text, re.S | re.I):
            for m in _URL.finditer(style[1]):
                yield style.start(1) + m.start(), m[1] or m[2] or m[3] or m[4] or "", bool(m[4])
    elif f.kind == ".css":
        for m in _URL.finditer(f.text):
            yield m.start(), m[1] or m[2] or m[3] or m[4] or "", bool(m[4])
    elif f.kind in (".js", ".mjs"):
        for m in _imports(f.text):
            yield m.start(1 if m[1] else 2), m[1] or m[2], True


@checker
def fonts(ctx):
    """A WOFF2 header holds the whole file's length; when the file is not that long the browser refuses it."""
    for rel in ctx.res.files:
        if not rel.lower().endswith(".woff2"):
            continue
        path = ctx.res.path / rel
        try:
            size = path.stat().st_size
            with path.open("rb") as f:
                head = f.read(12)
        except OSError:
            continue
        if len(head) < 12 or head[:4] != b"wOF2":
            ctx.report("FONT-WOFF2", rel, 1, "no WOFF2 header at the start of the file",
                       "copy the font again from its source in binary mode")
            continue
        declared = int.from_bytes(head[8:12], "big")
        if declared != size:
            missing = declared - size
            how = f"{missing:,} bytes short" if missing > 0 else f"{-missing:,} bytes too long"
            ctx.report("FONT-WOFF2", rel, 1, f"the WOFF2 header says {declared:,} bytes, the file is {size:,} ({how})",
                       "copy or download the font again in binary mode; padding it does not repair it")


@checker
def files(ctx):
    pages = _pages(ctx)
    if not pages:
        return
    res, have = ctx.res, ctx.res.client_files()
    page_folders = [posixpath.dirname(p) for _, p in pages]
    secure = (ctx.manifest.first("fx_version") or "") == "cerulean"
    todo, known = [p for _, p in pages], {f.rel: f for f in _web(ctx)}
    for rel in todo:  # grows: a page names a script, the script names the next one
        f = known.get(rel) or PageFile(res, rel)
        seen = set()
        for at, ref, needed in _references(f):
            ref = ref.strip()
            if not ref or ref in seen or re.search(r"[{}$<>+]|^(data|blob|javascript|about|mailto):|^#", ref):
                continue
            seen.add(ref)
            line = f.line(at)
            own = re.match(r"(?:nui://|https?://cfx-nui-)([^/]+)/(.*)", ref)
            path = re.split(r"[?#]", own[2] if own else ref)[0]
            if own and own[1] != ctx.name:
                other = ctx.others.get(own[1])
                if other and other.manifest_path and path not in other.client_files():
                    ctx.report(
                        "NUI-FILE",
                        f.rel,
                        line,
                        f"{own[1]} does not give `{path}` to clients" + ("" if path in other.files else ", it has no such file"),
                        f"add it to files {{}} of {own[1]}",
                        "warning",
                    )
                continue
            if not own and re.match(r"(https?:)?//", ref):
                if ref.startswith("http://") and secure:
                    ctx.report("NUI-HTTP", f.rel, line, f"{ref[:80]} is blocked: the page runs on https", "download the file into the resource")
                elif needed or re.search(r"\.js($|\?)", ref):
                    code = f.kind != ".css" and "integrity=" not in f.text[at:f.text.find(">", at)] and not re.search(r"\.css|fonts\.g|/css", ref)
                    ctx.report(
                        "NUI-REMOTE",
                        f.rel,
                        line,
                        f"loads {re.sub(r'[?].*', '', ref)[:90]}" + (" and runs it" if code else ""),
                        "download it into the resource and list it in files {}",
                        None if code else "info",
                    )
                continue
            if own:
                target = path
            elif path.startswith("/"):
                target = path.lstrip("/")
            else:
                target = posixpath.normpath(posixpath.join(posixpath.dirname(f.rel), path))
            if target in res.files and target not in todo and target.endswith(PAGE_TYPES):
                todo.append(target)
            if target in have:
                continue
            beside = next(
                (
                    posixpath.normpath(posixpath.join(d, target))
                    for d in page_folders
                    if d and posixpath.normpath(posixpath.join(d, target)) in res.files
                ),
                "",
            )
            if path.startswith("/") and not own and beside:
                ctx.report(
                    "NUI-BASE",
                    f.rel,
                    line,
                    f"`{path}` is looked for at the top of the resource, the file is {beside}",
                    "base: './'  -- in vite.config, then build again; by hand: a path without the first /",
                )
            elif target in res.files:
                ctx.report(
                    "NUI-FILE",
                    f.rel,
                    line,
                    f"`{target}` is not in files {{}}, so players do not get it",
                    f"files {{ '{posixpath.dirname(target) + '/' if posixpath.dirname(target) else ''}*{posixpath.splitext(target)[1]}' }}",
                    edit=[at_end(ctx.res.manifest_path.name, f"file '{target}'")], safe=True,
                )
            elif target.lower() not in {x.lower() for x in have}:
                ctx.report("NUI-FILE", f.rel, line, f"there is no `{target}`{built(res, target)}",
                           how_built(res, target) or "put the file there, or remove the line that asks for it", None if needed else "warning")


_HOST = re.compile(r"""["'`](https?)://([A-Za-z0-9_-]+)/""")
_HTML = re.compile(
    r"\.(?:innerHTML|outerHTML)\s*\+?=(?!=)\s*|\.insertAdjacentHTML\(\s*[^,]+,\s*|\$\([^()]*\)\.(?:html|append|prepend|before|after)\(\s*"
)
_GAME_LOG = re.compile(r"\bonLogLine\b[^}]*$")  # what the game itself tells a loading screen
_RAW_HTML = {
    ".vue": re.compile(r"\bv-html\s*="),
    ".svelte": re.compile(r"\{@html\b"),
    ".tsx": re.compile(r"dangerouslySetInnerHTML"),
    ".jsx": re.compile(r"dangerouslySetInnerHTML"),
}
_ASK = re.compile(r"(?<![\w.$])(?:window\.)?(alert|confirm|prompt)\(")
_VALUE = re.compile(
    r"""localStorage(?:\.setItem\(\s*|\s*\[\s*|\.)["'`]?(\w*(?:money|cash|bank|balance|inventory|items|job|grade|admin|perm|level|xp|token|license|coins)\w*)["'`]?\s*(?:,|\]\s*=|=(?!=))""",
    re.I,
)


def _raw_html(ctx) -> dict[str, list[tuple[str, int]]]:
    """{file: [(value, position)]} of what the scripts of the page write as HTML without making it safe."""
    texts = {f.rel: f.raw for f in _web(ctx) if not f.built and f.kind in (".html", ".htm", ".js", ".mjs")}
    if not any(_HTML.search(text) for text in texts.values()):
        return {}
    page, out = Page(texts, set(re.findall(r"\w+", " ".join(f.text for f in ctx.lua)))), {}
    for rel, text in texts.items():
        for m in _HTML.finditer(text):
            if "(" in m[0] and not text.startswith(("`", "'", '"'), m.end()) and not m[0].startswith(".insertAdjacentHTML") and ".html(" not in m[0]:
                continue  # jQuery's append and its like take elements too
            if _GAME_LOG.search(text, max(0, m.start() - 200), m.start()):
                continue
            for name, where, at in page.raw(rel, m.end()):
                out.setdefault(where, {})[(name, at)] = True
    return {rel: sorted(rows, key=lambda x: x[1]) for rel, rows in out.items()}


@checker
def pages(ctx):
    found = _pages(ctx)
    if not found:
        return
    secure = (ctx.manifest.first("fx_version") or "") == "cerulean"
    foreign: dict[str, tuple[str, int]] = {}
    own_calls = False
    written = _raw_html(ctx)
    for f in _web(ctx):
        if f.kind == ".css":
            continue
        for m in _HOST.finditer(f.text):
            scheme, host = m[1], m[2]
            if host.lower() in ("localhost", "nui-game-internal") or host.lower().startswith("cfx-nui-") or f.kind in SOURCE_TYPES:
                continue
            if scheme == "http" and secure:
                ctx.report(
                    "NUI-HTTP",
                    f.rel,
                    f.line(m.start()),
                    f"the call to http://{host}/ is blocked: the page runs on https",
                    "fetch(`https://${GetParentResourceName()}/name`, ...)",
                )
            if host.lower() == ctx.name.lower():
                own_calls = True
            else:
                foreign.setdefault(host, (f.rel, f.line(m.start())))
        if f.built:
            continue
        raw = _RAW_HTML.get(f.kind)
        spots = (
            [("", m.start()) for m in raw.finditer(f.text) if not ESCAPES.search(f.text[m.end() : m.end() + 200].split("\n")[0])]
            if raw
            else written.get(f.rel, [])
        )
        if spots:
            names = list(dict.fromkeys(name for name, _ in spots if name))
            lines = sorted({f.line(at) for _, at in spots})
            what = (
                f"{', '.join(f'`{x}`' for x in names[:3])} {'is' if len(names) == 1 else 'are'} written as HTML without escaping"
                if names
                else "values are written as HTML here"
            )
            more = f"; {len(names) - 3} more values in this file" if len(names) > 3 else ""
            others = (
                f" (also line{'s' if len(lines) > 2 else ''} {', '.join(map(str, lines[1:6]))}{', ...' if len(lines) > 6 else ''})"
                if len(lines) > 1
                else ""
            )
            ctx.report(
                "NUI-HTML",
                f.rel,
                lines[0],
                what + more + others,
                "element.textContent = value, or a function that replaces & < > \" ' with entities around every value",
            )
        asked = _ASK.search(f.text)
        if asked and not re.search(rf"\b(function|const|let|var|async)\s+{asked[1]}\b|[{{,]\s*{asked[1]}\s*[,}}]", f.text):
            ctx.report("NUI-DIALOG", f.rel, f.line(asked.start()), f"{asked[1]}() does nothing in the game", "draw the question in the page")
        kept = _VALUE.search(f.text)
        if kept:
            ctx.report(
                "NUI-STORAGE",
                f.rel,
                f.line(kept.start()),
                f"`{kept[1]}` is kept in localStorage: the player can change it, and other servers read it",
                "ask the server when the page opens",
            )
    for host, (rel, line) in foreign.items():
        other = ctx.others.get(host)
        if other and other.manifest_path:
            strict = (other.manifest.first("nui_callback_strict_mode") or "").lower()
            if strict == "true" or ctx.enhanced and strict != "false":
                ctx.report(
                    "NUI-CROSS",
                    rel,
                    line,
                    f"{host} lets only its own page call its callbacks",
                    f"post to this resource and go on with an export or event, or nui_callback_strict_mode 'false' in {host}",
                )
        elif not own_calls and len(foreign) == 1:
            ctx.report(
                "NUI-CROSS",
                rel,
                line,
                f"the page posts to `{host}`, this resource is called `{ctx.name}`",
                "fetch(`https://${GetParentResourceName()}/name`, ...) works under every name",
            )


# ---- Chromium 103 ------------------------------------------------------------------------------------------------------------

CSS_NEW = {  # what 103 ignores, and what a page loses with it
    ":has()": r":has\(",
    "@container": r"@container\b",
    "container units (cqw)": r"\d(cqw|cqh|cqi|cqb|cqmin|cqmax)\b",
    "dvh, svh and lvh": r"\d(dvh|svh|lvh|dvw|svw|lvw)\b",
    "color-mix()": r"\bcolor-mix\(",
    "oklch()": r"\b(oklch|oklab)\(",
    "light-dark()": r"\blight-dark\(",
    "subgrid": r"\bsubgrid\b",
    "@scope": r"@scope\b",
    "@starting-style": r"@starting-style\b",
    "anchor positioning": r"\b(anchor-name|position-anchor)\s*:",
    "field-sizing": r"\bfield-sizing\s*:",
    "translate:, rotate: and scale: as properties": r"[;{\s](translate|rotate|scale)\s*:(?!\s*(?:none|1)\s*[;}])",
    "mask-image without -webkit-": r"[;{\s]mask(-image)?\s*:",
}
JS_NEW = {
    "toSorted, toReversed, toSpliced": r"\.(toSorted|toReversed|toSpliced)\(",
    "Object.groupBy": r"\b(Object|Map)\.groupBy\(",
    "Promise.withResolvers": r"\bPromise\.withResolvers\(",
    "Array.fromAsync": r"\bArray\.fromAsync\(",
    "startViewTransition": r"\bstartViewTransition\(",
    "checkVisibility": r"\.checkVisibility\(",
    "showPopover": r"\.showPopover\(",
}


def _guards(f: PageFile, m: re.Match) -> bool:
    """The page has another way for older browsers: @supports, a line before with the same property, a test in the script."""
    text, at = f.text, m.start()
    if f.kind != ".css":
        name = re.search(r"\w+(?=\($)", m[0])
        if name and re.search(rf"\b{name[0]}\([\w$,]*\)\s*\{{\s*return\b[^{{}}]*$", text[max(0, at - 80) : at]):
            return True  # a library that wraps the method for those who use it
        return bool(
            name
            and re.search(rf"(\?\.\(|[!?(&|]\s*[\w.]*\.{name[0]}\b(?!\()|{name[0]}\s*\?\.|\b{name[0]}['\"]?\s+in\b|typeof [\w.]*{name[0]})", text)
        )
    head = text[:at]
    block = head.rfind("{") + 1
    prop = re.search(r"([\w-]+)\s*:[^;{}]*$", text[block : at + 1])
    if m[0].lstrip("; \n\t{").startswith("mask"):
        return "-webkit-mask" in text[max(0, block) : text.find("}", at)]
    if prop and re.search(rf"(^|[;\s]){re.escape(prop[1])}\s*:", text[block : block + prop.start()]):
        return True
    if re.search(r"@supports[^{]*$", head):
        return True
    opened = [x for x in re.finditer(r"@supports[^{]*\{", head) if text.count("{", x.start(), at) > text.count("}", x.start(), at)]
    return bool(opened)


@checker
def old_browser(ctx):
    if not ctx.enhanced or not _pages(ctx):
        return
    for f in _web(ctx):
        if f.kind not in (".css", ".js", ".mjs", ".html") or LIBRARY.search(f.rel):
            continue
        first, names = 0, []
        for table, kinds in ((CSS_NEW, (".css",)), (JS_NEW, (".js", ".mjs", ".html"))):
            for name, pattern in table.items() if f.kind in kinds else ():
                m = next((m for m in re.finditer(pattern, f.text) if not _guards(f, m)), None)
                if m:
                    names.append(name)
                    first = first or f.line(m.start() + (m[0][0] in ";{\n "))
        if names:
            ctx.report(
                "NUI-OLD-CHROME",
                f.rel,
                first,
                f"Chromium 103 does not know {', '.join(names[:4])}" + (f" and {len(names) - 4} more" if len(names) > 4 else ""),
                "write it the older way, [...list].sort() for toSorted; fivemforge ui <resource> --edition enhanced shows the page in that browser",
            )
    for f in ctx.res.files:
        if re.search(r"(^|/)vite\.config\.[mc]?[jt]s$", f):
            text = _COMMENT.sub(lambda m: m[1] or "", read_text(ctx.res.path / f))
            package = ctx.res.path / posixpath.dirname(f) / "package.json"
            vite = re.search(r'"vite"\s*:\s*"\D*(\d+)', read_text(package)) if package.is_file() else None
            target = re.search(r"target\s*:\s*\[?\s*[\"'](?:chrome(\d+)|es(\d+))", text)
            if target[1] and int(target[1]) > 103 if target else vite and int(vite[1]) >= 7:  # older ones build for Chrome 87
                ctx.report("NUI-OLD-CHROME", f, 1, "the build writes for newer browsers than Chromium 103", "build: { target: 'chrome103' }")


@checker
def build_base(ctx):
    """Before the first build there is no page to look at, only the settings."""
    if not ctx.res.manifest_path or not ctx.manifest.values("ui_page"):
        return
    for f in ctx.res.files:
        if re.search(r"(^|/)vite\.config\.[mc]?[jt]s$", f):
            text = _COMMENT.sub(lambda m: m[1] or "", read_text(ctx.res.path / f))
            folder = posixpath.dirname(f)
            page = ctx.manifest.first("ui_page") or ""
            if (
                not re.search(r"\bbase\s*:", text)
                and "://" not in page
                and page.startswith(f"{folder}/" if folder else "")
                and page not in ctx.res.files
            ):
                ctx.report("NUI-BASE", f, 1, "without `base` the built page asks for /assets/..., which is the top of the resource", "base: './'")
