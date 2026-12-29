"""From an exception and a module to words.

Where a row comes from: `source` is the code of FiveM (code/client/launcher/MiniDump.cpp, code/client/shared/Error.h, read 2026-12-29);
`reported` is what people see again and again, without a line of code behind it, and the answer says so.
"""
from __future__ import annotations

import re

ENDED_ITSELF = 0xDEED       # Error.h writes to this address on purpose, so that a dump is made

CODES = {
    0xC0000005: "it used memory that is not its own",
    0xC0000006: "a file of the game or of FiveM could not be read from the disk while it ran",
    0xC000001D: "it ran into something that is no program code",
    0xC0000094: "it divided by zero",
    0xC00000FD: "a function called itself without an end",
    0xC0000374: "its memory was damaged before; the place named here is only where it was noticed",
    0xC0000409: "it noticed damage in its own memory and stopped",
    0xC0000602: "it stopped itself",
    0x80000003: "it stopped itself at a check",
    0xE0000008: "the browser that draws the pages ran out of memory",
    0xE06D7363: "an error inside FiveM that nothing caught",
}

# (module, side, what it says, what to do, how sure). `side`: whose thing it is. The first that fits counts.
MODULES = [
    (r"nvwgf", "player", "the NVIDIA graphics driver", "update the driver, restart the PC", "source"),
    (r"nvppex", "player", "the game filters of NVIDIA", "switch the game filter off in the NVIDIA App", "source"),
    (r"atidxx|amdxx", "player", "the AMD graphics driver", "update the Radeon software, restart the PC", "source"),
    (r"guard64", "player", "Comodo Internet Security", "an exception for FiveM there, or another program", "source"),
    (r"\.asi$", "player", "a plugin the player put into the game", "take that file out of the `plugins` folder", "source"),
    (r"^(reshade|dxgi|dinput8|d3d9on12)", "player", "graphics or a plugin the player put into the game", "start once without it", "reported"),
    (r"^(d3d1[12]|igd)", "player", "the graphics driver", "update the driver; when it happens to everybody at one place, it is a model or a texture there", "reported"),
    (r"^citizen-devtools", "any", "the part of FiveM that ends a game which stopped responding",
     "the game stood still for too long: a client script that never waits, or a load the PC could not do in time", "source"),
    (r"^rage-graphics", "any", "the part of FiveM that draws", "the reason stands in the log", "source"),
    (r"^gta-streaming", "server", "loading a streamed file", "a broken or wrong model, texture or map", "reported"),
    (r"^citizen-scripting", "server", "running a script", "a native that got a wrong value or something that is gone", "reported"),
    (r"^(libcef|nui-)", "server", "drawing a page", "a page that uses much memory, a video or 3D in it", "reported"),
    (r"^(gta-(core|net|game)|citizen-|net|rage-)", "any", "a part of FiveM", "a newer FiveM; else what the log says before it", "reported"),
    (r"^(ntdll|kernelbase|kernel32|ucrtbase|vcruntime|msvcp)", "any", "Windows; the reason lies earlier", "the log before it", "reported"),
    (r"(?:GTA|Game)Process\.exe$|^GTA5", "server", "the game itself: nearly always a model, a collision, a texture, a data file or a full pool",
     "the place in the program does not name the file; what happened just before does", "reported"),
]


def of_module(name: str) -> dict:
    for rx, side, what, fix, sure in MODULES:
        if re.search(rx, name, re.I):
            return {"side": side, "what": what, "fix": fix, "sure": sure}
    return {}


def kind(code: int, parameters: tuple, module: str) -> tuple[str, str]:
    """(name of the kind, one sentence)."""
    if not code:
        return "no crash", "This is a picture of a program that was running, taken by somebody; it holds no crash."
    if ENDED_ITSELF in parameters:
        if module.lower().startswith("citizen-devtools"):
            return "stopped responding", "The game stood still for too long, and FiveM ended it."
        if module.lower().startswith("rage-graphics"):
            return "graphics error", "FiveM ended the game itself, because drawing failed for good."
        return "ended itself", "FiveM noticed an error it cannot go on with and ended the game itself."
    if code == 0xE0000008 or module.lower().startswith("libcef"):
        return "page", "The browser that draws the pages of resources crashed."
    if code == 0xC0000005 and len(parameters) > 1:
        how = {0: "read", 1: "write", 8: "run"}.get(parameters[0], "use")
        what = "something that is not there (an empty reference)" if parameters[1] < 0x10000 else "memory that is not its own"
        return "crash", f"The program wanted to {how} {what}."
    if code in CODES:
        return "crash", f"The program crashed: {CODES[code]}."
    return "crash", f"The program crashed with the Windows code 0x{code:08X}."
