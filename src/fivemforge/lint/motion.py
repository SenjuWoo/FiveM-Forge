"""Rules about pages that move, play and live inside a phone: what works on the PC of the author and nowhere else."""

from __future__ import annotations

import re

from . import checker, rule
from .nui import SOURCE_TYPES, _web

rule(
    "NUI-RATE",
    "warning",
    "Something moves by a fixed step in every frame",
    "The page is drawn as often as the player's screen: 60, 144 or 240 times a second. A step without the time in it is then four times as fast for one player as for another.",
)
rule(
    "NUI-GAMEPAD",
    "warning",
    "The page asks the browser for the controller",
    "The browser in the game gets no controller from FiveM: read it in the client script and send the page what was pressed.",
)
rule(
    "NUI-PARENT",
    "warning",
    "GetParentResourceName does not exist inside a phone",
    "FiveM puts the function into the page of a resource. An app of a phone is a page inside that page, where it is missing and stops the script.",
)

SCRIPTS = (".js", ".mjs", ".html", ".htm", *SOURCE_TYPES)
_MAKES = re.compile(r"(?:function\s+([\w$]+)\s*\(([^()]*)\)|(?:const|let|var)\s+([\w$]+)\s*=\s*(?:async\s*)?(?:function\s*)?\(?([^()=]*)\)?\s*(?:=>)?)\s*\{")
_MOVES = re.compile(r"(?:\b|\.)(x|y|left|top|angle|rotation|offset[XY]?|pos[XY]?|scroll(?:Top|Left)?)\s*[+-]=")
_TIMED = re.compile(r"\b(performance\.now|Date\.now|dt|delta\w*|elapsed\w*|timestamp|now)\b")
_PHONES = re.compile(r"\b(AddCustomApp|addCustomApp|AddApplication)\b|['\"](lb-phone|gksphone|qs-smartphone|yseries|17mov_Phone)['\"]")
_NAME = re.compile(r"(?<![\w$.?])(?:window\.)?GetParentResourceName\(\)")


def _functions(text: str) -> dict[str, tuple[str, str, int]]:
    """{name: (parameters, body, where the body starts)}, braces counted: good enough for code without strings full of them."""
    out = {}
    for m in _MAKES.finditer(text):
        deep, at = 1, m.end()
        while deep and at < len(text):
            deep += {"{": 1, "}": -1}.get(text[at], 0)
            at += 1
        out[m[1] or m[3]] = (m[2] if m[1] else m[4] or "", text[m.end() : at], m.end())
    return out


def _timed(params: str, body: str) -> bool:
    names = re.findall(r"[\w$]+", params)
    return bool(_TIMED.search(body)) or any(re.search(rf"(?<![\w$.]){re.escape(n)}\b", body) for n in names)


@checker
def motion(ctx):
    client = "\n".join(f.text for f in ctx.lua if "client" in f.sides)
    shown = set(re.findall(r"[\w./-]+\.html", client)) if _PHONES.search(client) else set()
    own = ctx.manifest.first("ui_page") or ""
    both = own and not any(own.endswith(x.rsplit("/", 1)[-1]) for x in shown)  # a page of its own beside the app: only the app's file is certain
    for f in _web(ctx):
        if f.built or f.kind not in SCRIPTS:
            continue
        if "requestAnimationFrame" in f.text:
            made = _functions(f.text)
            for name, (params, body, at) in made.items():
                if not re.search(rf"requestAnimationFrame\(\s*{re.escape(name)}\s*\)", body) or _timed(params, body):
                    continue
                spots = [(body, at)] + [(made[c][1], made[c][2]) for c in re.findall(r"(?<![\w$.])([\w$]+)\(\)", body) if c in made and c != name and not _timed(*made[c][:2])]
                step = next(((m, start) for text, start in spots if (m := _MOVES.search(text))), None)
                if step:
                    ctx.report("NUI-RATE", f.rel, f.line(step[1] + step[0].start()), f"`{step[0][1]}` moves by the same step in every frame of {name}()",
                               "let the frame tell the time: function frame(now) { const dt = (now - last) / 1000; last = now; x += speed * dt; ... }")
                    break
        pad = f.text.find("navigator.getGamepads")
        if pad >= 0:
            ctx.report("NUI-GAMEPAD", f.rel, f.line(pad), "navigator.getGamepads() stays empty in the game", "client script: IsDisabledControlJustPressed(2, control), then SendNUIMessage; `new page` brings it")
        name = shown and (not both or any(x.endswith(f.rel) for x in shown)) and _NAME.search(f.text)
        if name:
            ctx.report("NUI-PARENT", f.rel, f.line(name.start()), "inside the phone GetParentResourceName is not a function", "window.GetParentResourceName?.() ?? location.hostname.replace(/^cfx-nui-/, '')")
