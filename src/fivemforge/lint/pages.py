"""What a page and its client script say to each other: the names of callbacks and messages, the way out with Escape, a script that does not parse."""
from __future__ import annotations

import re
from difflib import get_close_matches

from .. import luaparse as lp
from ..flow import Code
from ..jsscan import broken
from ..repair import close, on_line
from . import checker, rule
from .mistakes import value_of
from .nui import PageFile, _pages, _web
from .nui_script import SEND
from .scripts import once

rule("NUI-BROKEN", "error", "A script of the page does not parse", "One bracket or quote too few, and the browser runs nothing of the whole script: the page stays empty.")
rule("NUI-NAME", "error", "The page calls a callback that the client does not have", "Upper and lower case count. The page waits for an answer that never comes, and the focus stays with it.")
rule("NUI-ACTION", "error", "The script sends a message that the page does not know", "The page compares the name in the message with the names it knows. An unknown one is dropped in silence.")
rule("NUI-ESCAPE", "warning", "The page takes the focus and does not answer to Escape",
     "While a page has the focus the game gets no key, not even the pause menu. Players press Escape first; without it they have to quit the game when a button fails.")

HOST = r"https?://(?:\$\{\s*(?:window\.)?GetParentResourceName\(\)\s*\}|\$\{\s*\w+\s*\}|%s)/"
SCRIPT = re.compile(r"<script\b([^>]*)>(.*?)</script\b[^>]*>", re.S | re.I)
RUNS = re.compile(r"\btype\s*=\s*[\"']?(?!module|text/javascript|application/javascript)", re.I)  # another type is no script for the browser
ESCAPE = re.compile(r"\bEscape\b|(?i:[\"'`]esc(?:ape)?[\"'`]|(?<!\w)[.@:]esc(?:ape)?\b|\w\.esc(?:ape)?\b)|(?:keyCode|which|code)\s*={2,3}\s*27|\b27\s*={2,3}|case\s+27\b|\[\s*27\b|\b27\s*:")
LEAVES = {200, 177, 322, 194, 202}  # controls a script reads to close a page that keeps the input
MUST = re.compile(r"(?i)char(?:acter)?s?(?![a-z])|character|spawn|register|login")
KEYS = ("action", "type", "event", "eventName", "method", "name")
HELPER = re.compile(r"\bfunction\s+(\w+)\s*\(\s*(\w+)[^)]*\)\s*\{|\b(\w+)\s*=\s*(?:async\s*)?(?:function\s*)?\(?\s*(\w+)[^)=]*\)?\s*(?:=>)?\s*\{?")


def _scripts(f: PageFile) -> list[tuple[int, int]]:
    if f.kind in (".js", ".mjs"):
        return [(0, len(f.raw))]
    if f.kind not in (".html", ".htm"):
        return []
    return [(m.start(2), m.end(2)) for m in SCRIPT.finditer(f.raw) if not RUNS.search(m[1])]


@checker
def page_talk(ctx):
    if not any(key == "ui_page" for key, _ in _pages(ctx)):
        return
    web = _web(ctx)
    for f in web:
        for a, b in _scripts(f) if not f.built else ():
            if hit := broken(f.raw, a, b):
                at, there, wanted = hit
                if not there:
                    what, fix = f"`{f.raw[at]}` is never closed", f"add the missing `{wanted}`"
                elif there in "'\"":
                    what, fix = f"a text that begins with {there} does not end on its line", f"add the missing {there}, or use ` ` for a text of several lines"
                else:
                    what = f"`{there}` stands where `{wanted}` belongs" if wanted else f"`{there}` closes nothing"
                    fix = f"add the missing `{wanted}`" if wanted else f"remove it, or add the bracket that `{there}` closes"
                ctx.report("NUI-BROKEN", f.rel, f.line(at), f"{what}: nothing of this script runs", fix)
    report, code = once(ctx), Code.of(ctx.run)
    side = code.side(ctx.res, "client")
    if any("client" in sides for _, sides, _ in code.foreign(ctx.res)):
        return  # the other half of the talk is not in Lua
    _callbacks(ctx, side, web)
    _actions(side, web, report)
    _way_out(side, web, report)


# ---- names -------------------------------------------------------------------------------------------------------------------------------------------

def _callbacks(ctx, side, web) -> None:
    known: set[str] = set()
    if side.dynamic:
        return
    said: set[str] = set()  # another library can register it: xLib.nui.register('close', ...)
    for s in [*side.scripts, *side.imports]:
        said |= {n.value for n in s.nodes if n.k == "Str"}
        for c in s.calls:
            if (lp.callee(c) or "").lower() in ("registernuicallback", "registernuicallbacktype", "registerrawnuicallback") and c.args:
                text = side.text(c.args[0], s)
                if not text or "\0" in text:
                    return
                known.add(text)
    host = HOST % re.escape(ctx.name)
    for f in web:
        if f.built or f.kind == ".css":
            continue
        asked = [(m.start(1), m[1]) for m in re.finditer(host + r"([\w:.-]+)[\"'`]", f.text)]
        for m in HELPER.finditer(f.text):
            name, param = m[1] or m[3], m[2] or m[4]
            if re.search(host + rf"(?:\$\{{\s*{param}\s*\}}|[\"'`]\s*\+\s*{param}\b)", f.text[m.end():m.end() + 600]):  # const post = (name) => fetch(`https://.../${name}`)
                asked += [(c.start(1), c[1]) for c in re.finditer(rf"(?<![\w.$]){name}\(\s*[\"'`]([\w:.-]+)[\"'`]", f.text)]
        for at, name in asked:
            if name in known or name in said:
                continue
            near = _near(name, known, 0.75)
            ctx.report("NUI-NAME", f.rel, f.line(at), f"no script registers the callback '{name}'" + (f", did you mean '{near}'?" if near else ""),
                       f"'{near}'" if near else f"RegisterNUICallback('{name}', function(data, cb) cb({{}}) end)", None if near else "warning",
                       edit=[on_line(f.rel, f.line(at), name, near)] if near else None, safe=bool(near) and close(name, near))


def _near(name: str, known, how: float) -> str:
    return next((k for k in sorted(known) if k.lower() == name.lower()), "") or next(iter(get_close_matches(name, sorted(known), 1, how)), "")


def _sent(side):
    """(script, call, key, name) for every message with one plain name: SendNUIMessage({ action = 'open' })."""
    for s in side.listed:
        for c in s.calls:
            if lp.callee(c) in SEND and c.args and side.live(c, s) and (table := value_of(c.args[0])).k == "Table":
                for k, v in table.items:
                    if k is not None and k.k == "Str" and k.value in KEYS and value_of(v).k == "Str":
                        yield s, c, k.value, value_of(v).value


def _actions(side, web, report) -> None:
    texts = [f.raw for f in web if f.kind != ".css"]
    if not any("message" in t for t in texts):
        return
    compared = {k: {m[1] for t in texts for m in re.finditer(rf"\b{k}\s*={{2,3}}\s*[\"'`]([^\"'`]+)[\"'`]", t)}
                | {m[1] for t in texts if re.search(rf"switch\s*\([^)]*\b{k}\s*\)", t) for m in re.finditer(r"\bcase\s+[\"'`]([^\"'`]+)[\"'`]", t)} for k in KEYS}
    rest = {k for k in KEYS if any(re.search(rf"\b{k}\s*(?:!==?|={{2,3}}\s*[\"'`][^\"'`]+[\"'`]\s*\?)|\bdefault\s*:", t) for t in texts)}  # an answer for every other name
    for s, c, key, name in _sent(side):
        have = compared[key]
        if not have or key in rest or not name or any(name in t for t in texts):
            continue  # without a comparison the page picks its answer in a way that is not read here
        near = _near(name, have, 0.6)
        report("NUI-ACTION", s, c.line, f"the page has no answer to {key} = '{name}'; it knows {', '.join(repr(x) for x in sorted(have)[:5])}",
               f"{key} = '{near}'" if near else f"in the page: if (event.data.{key} === '{name}') {{ ... }}",
               edit=[on_line(s.rel, c.line, name, near)] if near else None, safe=bool(near) and close(name, near))


# ---- Escape ----------------------------------------------------------------------------------------------------------------------------------------

def _way_out(side, web, report) -> None:
    if any(ESCAPE.search(f.raw) for f in web if f.kind != ".css") or not any(_scripts(f) for f in web):
        return
    taken = None
    for s in side.scripts:
        for c in s.calls:
            name = lp.callee(c) or ""
            if name.lower() == "registernuicallback" and c.args and MUST.search(side.text(c.args[0], s) or ""):
                return  # who has no character yet has nowhere to go back to
            if name in ("ShutdownLoadingScreenNui", "ShutdownLoadingScreen"):
                return
            if name == "SetNuiFocusKeepInput" and c.args and c.args[0].k != "False":
                return
            if re.match(r"Is(?:Disabled)?Control(?:Just)?(?:Pressed|Released)$", name) and len(c.args) > 1 and getattr(value_of(c.args[1]), "value", None) in LEAVES:
                return
            if name == "SetNuiFocus" and c.args and c.args[0].k != "False" and s in side.listed:
                taken = taken or (s, c)
    if taken:
        report("NUI-ESCAPE", taken[0], taken[1].line, "the page gets the focus here, and none of its files looks for Escape",
               "window.addEventListener('keydown', (e) => { if (e.key === 'Escape') fetch(`https://${GetParentResourceName()}/close`, { method: 'POST', body: '{}' }) })")
