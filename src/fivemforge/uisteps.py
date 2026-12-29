"""The language of a scenario: which steps there are, what each takes, and the check before anything runs. Guide: ui-scenarios."""

from __future__ import annotations

from pathlib import Path

from .resources import Resource
from .util import ForgeError, dumps, load_json, short

VERBS = {
    "send": "a message for the page, as SendNUIMessage sends it",
    "command": "live: run a client command, such as the one that opens the page",
    "lua": "live: Lua with `player` and `sim` of the test API",
    "load": "loading screen: progress up to this fraction, `over` milliseconds",
    "wait": "milliseconds",
    "click": "left click on a target",
    "hover": "mouse over a target",
    "drag": "drag a target `by` [x, y] pixels, or `to` another target",
    "scroll": "mouse wheel over a target, `by` pixels",
    "type": "text, `into` a target",
    "press": "a key: Escape, ArrowDown, Tab, Shift+Tab, a; `times`",
    "hold": "a key, held for `over` milliseconds (500)",
    "down": "a key goes down and stays down",
    "up": "a key goes up again",
    "rightclick": "right click on a target",
    "touch": "a tap with a finger on a target",
    "swipe": "a quick stroke over a target, `by` [x, y] pixels",
    "pad": "a button of the controller, as Page sends it: up, down, left, right, accept, back, previous, next",
    "play": "games of the kit: let the demo player play for so many milliseconds, at once",
    "sound": "a sound was played since the last step that asked: click, open, close, error, success, or a file name",
    "see": "a target, or a list, is visible",
    "gone": "a target, or a list, is not visible",
    "text": "{target: text it must contain}",
    "focused": "the target has keyboard focus",
    "called": "a callback was called, `with` these fields, `times` in total",
    "not_called": "a callback was not called",
    "js": "an expression in the page that must be truthy",
    "shot": "take a picture and check the layout",
}
FOCUSED = ("click", "type", "press", "drag", "hover", "scroll", "hold", "down", "up", "rightclick", "touch", "swipe", "play")
EXTRA = {"over", "by", "to", "into", "times", "with", "within", "note"}
PAD = ("up", "down", "left", "right", "accept", "back", "previous", "next")
NUMBER = (int, float)
# What a value must be: (test, words for the message). A verb that is not here takes a string; `send` and `with` take anything.
VALUES = {
    **dict.fromkeys(("load", "wait", "over", "times", "within", "play"), (lambda v: isinstance(v, NUMBER) and not isinstance(v, bool) and v >= 0, "a number")),
    **dict.fromkeys(("see", "gone"), (lambda v: all(isinstance(x, str) for x in (v if isinstance(v, list) else [v])), "a target or a list of targets")),
    **dict.fromkeys(("type", "shot"), (lambda v: isinstance(v, (str, *NUMBER)), "a text")),
    "text": (lambda v: isinstance(v, dict) and not any(isinstance(x, (dict, list)) for x in v.values()), 'an object: {"#title": "words it must contain"}'),
    **dict.fromkeys(("send", "with", "note"), (lambda v: True, "")),
}
STRING = (lambda v: isinstance(v, str), "a text")
BY = {
    "drag": (lambda v: isinstance(v, list) and len(v) == 2 and all(isinstance(x, NUMBER) for x in v), "two numbers, [x, y] in pixels"),
    "scroll": (lambda v: isinstance(v, NUMBER), "a number of pixels"),
}
BY["swipe"] = BY["drag"]
VALUES["pad"] = (lambda v: v in PAD, f"one of {', '.join(PAD)}")
WORLD = {"items", "jobs", "files", "convars", "sql"}  # what Sim.new takes and JSON can hold
LIVE = {"players", "lua", "framework", *WORLD}
REPLY = {"reply", "after", "status", "send", "never"}
TOP = {"title", "page", "live", "focus", "handover", "callbacks", "steps", "radar", "languages", "closes", "blur"}


def scenario(path: Path) -> dict:
    try:
        s = load_json(path)
    except ValueError as e:
        raise ForgeError(f"{path.name} is not valid JSON: {e}", "fix the file", next="fivemforge guide ui-scenarios") from e
    return checked(s, path.stem)


def checked(s: dict, name: str) -> dict:
    where = f"scenario {name}"
    hint = "fivemforge guide ui-scenarios"
    if not isinstance(s, dict) or not isinstance(s.get("steps"), list):
        raise ForgeError(f"{where} has no steps", 'a scenario is {"title": "..", "steps": [..]}', next=hint)
    if set(s) - TOP:
        raise ForgeError(f"{where}: unknown field {sorted(set(s) - TOP)[0]!r}", f"fields: {', '.join(sorted(TOP))}", next=hint)
    live = s.get("live")
    if isinstance(live, dict) and set(live) - LIVE:
        raise ForgeError(f"{where}: unknown field {sorted(set(live) - LIVE)[0]!r} in live", f"fields: {', '.join(sorted(LIVE))}", next=hint)
    for cb, rows in (s.get("callbacks") or {}).items():
        for r in rows if isinstance(rows, list) else [rows]:
            if not isinstance(r, dict) or set(r) - REPLY:
                raise ForgeError(
                    f"{where}: callback {cb!r} needs an object with {', '.join(sorted(REPLY))}", f'"{cb}": {{"reply": {{"ok": true}}}}', next=hint
                )
    for i, step in enumerate(s["steps"], 1):
        verbs = [k for k in step if k in VERBS] if isinstance(step, dict) else []
        if len(verbs) != 1 or set(step) - set(VERBS) - EXTRA:
            bad = sorted(set(step) - set(VERBS) - EXTRA) if isinstance(step, dict) else []
            raise ForgeError(
                f"{where}, step {i}: " + (f"unknown field {bad[0]!r}" if bad else "a step has exactly one verb"),
                f"verbs: {', '.join(VERBS)}",
                next=hint,
            )
        if verbs[0] in ("drag", "swipe") and "by" not in step and not (verbs[0] == "drag" and "to" in step):
            raise ForgeError(f"{where}, step {i}: {verbs[0]!r} needs `by`", f'{{"{verbs[0]}": "#window", "by": [120, 0]}}', next=hint)
        for key, value in step.items():
            fits, words = BY.get(verbs[0], STRING) if key == "by" else VALUES.get(key, STRING)
            if not fits(value):
                raise ForgeError(f"{where}, step {i}: {key!r} is {short(dumps(value), 60)} and has to be {words}", f"{verbs[0]}: {VERBS[verbs[0]]}", next=hint)
        if verbs[0] in ("command", "lua") and not s.get("live"):
            raise ForgeError(
                f"{where}, step {i}: {verbs[0]!r} needs the resource's scripts", 'add "live": true to the scenario, or use "send"', next=hint
            )
    return {"name": name, "title": name.replace("_", " ").replace("-", " "), **s}


def scenarios_of(res: Resource) -> list[Path]:
    return sorted((res.path / "tests" / "ui").glob("*.json"))
