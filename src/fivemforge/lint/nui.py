"""Rules about pages: what the client script does with the page, and what the page itself can do inside the game.

The facts come from nui-resources, nui-core and loading-screens-five of the FiveM source, or were measured in both browser versions.
"""
from __future__ import annotations

import posixpath
import re
from functools import cached_property

from ..jshtml import ESCAPES, Page
from ..repair import at_end
from ..util import read_text
from . import checker, rule
from .manifest_paths import built, how_built

rule(
    "NUI-FILE",
    "error",
    "The page asks for a file the client does not have",
    "Only what files{}, ui_page and the script lines of the manifest name is downloaded; everything else is a 404 in the page.",
)
rule(
    "NUI-ORDER",
    "warning",
    "The page needs a file of a resource that may not have started yet",
    "The address of a resource exists only after its start. Players start everything in the order of the server, and a resource that was restarted goes to "
    "the end of it. The page then stays without its script or its look. A loading screen opens before all others: it can only use its own files.",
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

PAGE_TYPES = (".html", ".htm", ".js", ".mjs", ".css")
SOURCE_TYPES = (".tsx", ".jsx", ".ts", ".vue", ".svelte")
LIBRARY = re.compile(
    r"(^|/)(jquery|vue|react|bootstrap|howler|moment|chart|sweetalert|three|gsap|anime|popper|axios|lodash|toastr|swiper|quill)[\w.-]*\.js$|\.min\.(js|css)$",
    re.I,
)


# ---- the page --------------------------------------------------------------------------------------------------------------------------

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


def _order(ctx, f, at: int, line: int, other: str, said: set) -> None:
    """A tag of the page itself that takes a script or a style from another resource."""
    a, b = f.text.rfind("<", 0, at), f.text.find(">", at)
    tag = f.text[a:b]
    if f.kind not in (".html", ".htm") or not re.match(r"<(script|link)\b", tag, re.I) or (f.rel, other) in said:
        return
    said.add((f.rel, other))
    if any(posixpath.normpath(p.split("?")[0]) == f.rel for p in ctx.manifest.values("loadscreen")):
        ctx.report("NUI-ORDER", f.rel, line, f"the loading screen opens before {other} has started: this file never comes", "copy it into this resource", "error")
    elif "onerror" not in tag and other not in ctx.manifest.values("dependency") + ctx.manifest.values("dependencie"):
        ctx.report("NUI-ORDER", f.rel, line, f"when {other} starts after {ctx.name}, or was restarted before somebody joins, this file does not come",
                   f"dependency '{other}' in the manifest, or let the page try again: onerror=\"setTimeout('location.reload()',1000)\"")


@checker
def files(ctx):
    pages = _pages(ctx)
    if not pages:
        return
    res, have = ctx.res, ctx.res.client_files()
    page_folders = [posixpath.dirname(p) for _, p in pages]
    secure = (ctx.manifest.first("fx_version") or "") == "cerulean"
    todo, known = [p for _, p in pages], {f.rel: f for f in _web(ctx)}
    ordered: set = set()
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
                _order(ctx, f, at, line, own[1], ordered)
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
        if asked and not re.search(rf"\b(function|const|let|var|async)\s+{asked[1]}\b|[{{,]\s*{asked[1]}\s*[,}}]|[{{,]\s*{asked[1]}\s*\([^()]*\)\s*\{{", f.text):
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
