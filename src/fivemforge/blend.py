"""Blender without a window, with Sollumz in a profile of its own (the user's Blender settings are never touched).

    from .. import blend
    result = blend.run("prop.py", {"out": str(folder), "name": "crate"})     # a script in blender/

A script reads its input with `from forge_bl import args, done` and ends with `done({...})`; an exception becomes a
ForgeError with the last lines of the traceback. Sollumz exports CodeWalker XML; rage.to_bin makes the game file.
"""
from __future__ import annotations

import json
import os
import re
import tempfile
from pathlib import Path

from . import toolchain
from .util import PKG, ForgeError, download, home, run_proc, tail, tools_dir, which, write_bytes

SCRIPTS = PKG / "blender"
SOLLUMZ = ("https://github.com/Sollumz/Sollumz/releases/download/v2.9.1/Sollumz.zip",
           "547b996073215b23f087d06a3f7f98f1353c987690bb9ba795a38a0659432e3e", "2.9.1")
OLDEST = (4, 2, 0)      # for Sollumz 2.9; tested with 5.3.1
MARK = "@@forge "


def profile() -> Path:
    return tools_dir() / "blender-profile"


def blender() -> str:
    exe = which("blender")
    if not exe:
        raise ForgeError("Blender is not on this PC", "the forge brings it with everything it needs; one of your own (4.2 to 5.3; 4.5.10 LTS and 5.3.1 are tested): `fivemforge config tools.blender=<path of the program>`",
                         next="fivemforge setup blender")
    return exe


def _program(exe: str) -> str:
    """Another Blender behind the same name starts without the add-on, so the one that was set up is remembered."""
    s = os.stat(exe)
    return f"{exe} {s.st_size} {int(s.st_mtime)}"


def _env() -> dict:
    # A set CI variable makes Sollumz install PyMateria, whose licence a person has to accept.
    return {"BLENDER_USER_RESOURCES": str(profile()), "CI": "", "PYTHONPATH": "", "PYTHONUTF8": "1"}


def probe() -> dict:
    mark, exe = profile() / "forge-ready", which("blender")
    if not exe or not mark.is_file():
        return {"ready": False, "fix": "fivemforge setup blender"}
    version, _, program = mark.read_text(encoding="utf-8").strip().partition("\n")
    stale = not version.endswith(f"Sollumz {SOLLUMZ[2]}") or program and program != _program(exe)
    return {"ready": True, "version": version, "path": exe, **({"fix": "fivemforge setup blender"} if stale else {})}


def _blender(*args, timeout: float = 600) -> dict:
    return run_proc([blender(), "--background", *args], timeout=timeout, env=_env())


def _version() -> tuple[int, ...]:
    m = re.search(r"Blender (\d+)\.(\d+)(?:\.(\d+))?", run_proc([blender(), "--version"], timeout=120)["stdout"]) if which("blender") else None
    return tuple(int(x or 0) for x in m.groups()) if m else ()


def install(**_) -> dict:
    """Blender itself when there is none that Sollumz can use, then Sollumz."""
    version = _version()
    if version < OLDEST:
        toolchain.install("blender")
        version = _version()
        if version < OLDEST:        # config.json names another one, and that comes first
            raise ForgeError(f"Blender {'.'.join(map(str, version)) or '?'} at {blender()} is too old for Sollumz",
                             "use the one the forge brought", next="fivemforge config tools.blender=")
    arc = home() / "cache" / "Sollumz-2.9.1.zip"
    download(SOLLUMZ[0], arc, SOLLUMZ[1])
    profile().mkdir(parents=True, exist_ok=True)
    r = _blender("--command", "extension", "install-file", "-r", "user_default", "-e", arc)
    if r["code"] != 0:
        raise ForgeError("Sollumz did not install", "\n".join(tail(r["stdout"] + r["stderr"], 8)))
    r = _blender("--python-exit-code", "1", "--python", SCRIPTS / "install_sollumz.py")
    if r["code"] != 0:
        raise ForgeError("Sollumz could not fetch its szio dependency", "\n".join(tail(r["stdout"] + r["stderr"], 8)))
    check = run("install_sollumz.py", {"check": True}, need=False)  # a new process: only now are the dependencies loaded
    if not check.get("ready"):
        raise ForgeError("Sollumz is installed but its operators are missing", "fivemforge setup blender --force")
    text = f"Blender {'.'.join(map(str, version))}, Sollumz {SOLLUMZ[2]}"
    write_bytes(profile() / "forge-ready", f"{text}\n{_program(blender())}".encode())
    return {"version": text}


def run(script, args: dict | None = None, blend_file=None, timeout: float = 900, need: bool = True) -> dict:
    """Run one of blender/*.py (or any path) and return what it passed to done()."""
    if need and not (profile() / "forge-ready").is_file():
        raise ForgeError("Blender with Sollumz is not set up yet", "about a minute; Blender comes with it when this PC has none", next="fivemforge setup blender")
    path = Path(script) if Path(script).is_absolute() else SCRIPTS / script
    if not path.is_file():
        raise ForgeError(f"no Blender script {script}", f"scripts live in {SCRIPTS}")
    with tempfile.TemporaryDirectory(prefix="forge-bl-") as td:
        job = Path(td) / "args.json"
        job.write_text(json.dumps({"args": args or {}, "lib": str(SCRIPTS)}), encoding="utf-8")
        argv = [*([blend_file] if blend_file else []), "--python-exit-code", "1", "--python", SCRIPTS / "forge_bl.py", "--", path, job]
        r = _blender(*argv, timeout=timeout)
    for line in reversed(r["stdout"].splitlines()):
        if line.startswith(MARK):
            out = json.loads(line[len(MARK):])
            if "error" in out:
                trace = "\n".join(out.get("trace", [])[-6:])
                raise ForgeError(f"{path.name}: {str(out['error']).strip()}", "check the input file; trace and blender_log say where it stopped",
                                 trace=trace, blender_log=notes(r["stdout"])[:6])
            log = notes(r["stdout"] + "\n" + r["stderr"])
            return {**out["result"], **({"blender_warnings": log} if log else {})}
    why = "it ran out of time" if r["timed_out"] else f"it ended without a result, exit code {r['code']}"
    raise ForgeError(f"{path.name}: {why}", "\n".join(tail(r["stdout"] + r["stderr"], 8)))


def notes(text: str) -> list[str]:
    """Sollumz reports a skipped mesh or bound only in its log and still says FINISHED, so its complaints are kept."""
    rows = []
    for line in text.splitlines():
        noise = r"(?i)deprecat|addon_utils|cycles|hiprt|oneapi|optix|EGL|not freed"
        if re.search(r"\b(WARNING|ERROR|Warning|Error)\b", line) and not re.search(noise, line):
            row = re.sub(r"\x1b\[[0-9;]*m", "", line).strip()[:300]
            if row not in rows:
                rows.append(row)
    return rows[:20]
