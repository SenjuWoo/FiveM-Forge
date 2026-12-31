"""The scripts of a resource behind its page: the simulator stays up and answers what the page and the scenario ask."""

from __future__ import annotations

import json
import queue
import re
import subprocess
import tempfile
import threading
import time

from . import frameworks, simbuild, simrun
from .resources import Resource
from .uisteps import WORLD
from .util import NO_WINDOW, ForgeError, dumps


def radar_box(width: int, height: int) -> dict:
    """Fractions of the screen where the game draws the minimap at the default safe zone: always inside the centred 16:9 area."""
    wide = min(1.0, height * 16 / 9 / width)
    margin = 0.025
    return {
        "x": round((1 - wide) / 2 + wide * (margin - 0.0045), 5),
        "y": round(1 - margin + 0.002 - 0.188888, 5),
        "w": round(0.150 * wide, 5),
        "h": 0.188888,
    }


class Live:
    """A simulator process that stays up: sim/nui.lua."""

    def __init__(self, plan: dict, page: str, size: tuple[int, int], options: dict):
        exe = simbuild.require()
        self.folder = tempfile.TemporaryDirectory(prefix="fivemforge-")
        pf = simrun.write_plan({**plan, "mode": "nui", "page": page}, self.folder.name)
        self.proc = subprocess.Popen(
            [str(exe), "run", str(simrun.SIM / "main.lua"), str(pf)],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            creationflags=NO_WINDOW,
        )
        self.lines: queue.Queue = queue.Queue()
        self.reader = threading.Thread(target=self._read, daemon=True)
        self.reader.start()
        self.focus, self.keep, self.blur, self.closed, self.errors, self.at = [False, False], False, False, False, [], time.monotonic()
        w, h = size
        box = radar_box(w, h)
        # What the client script measures must match the screen the page is on.
        setup = (
            f"sim:mock('GetActiveScreenResolution', function() return nil, {w}, {h} end, 'client')\n"
            f"sim:mock('GetScriptGfxPosition', function(x, y) return nil, {box['x']} + (x + 0.0045) * {box['w']} / 0.150, {box['y']} + (y - 0.002 + 0.188888) end, 'client')\n"
            f"sim:mock('GetAspectRatio', function() return {w / h} end, 'client')\n"
        )
        self.out = self.ask({"op": "start", "players": options.get("players", 1), "setup": setup, "lua": options.get("lua"),
                             "world": {k: v for k, v in options.items() if k in WORLD}}, 60)

    def _read(self) -> None:
        for line in self.proc.stdout:
            self.lines.put(line)
        self.lines.put(None)

    def ask(self, request: dict, timeout: float = 30) -> dict:
        self.proc.stdin.write((dumps(request) + "\n").encode("utf-8"))
        self.proc.stdin.flush()
        while True:
            try:
                line = self.lines.get(timeout=timeout)
            except queue.Empty:
                raise ForgeError(f"the simulator did not answer {request['op']!r} in {timeout:.0f} s", "a client script loops without Wait") from None
            if line is None:
                raise ForgeError("the simulator stopped", "run `fivemforge boot` on the resource; it shows the reason")
            if line.startswith(b"{"):
                break
        r = json.loads(line)
        self.focus, self.keep, self.closed = r.get("focus") or [False, False], bool(r.get("keep")), bool(r.get("loadingDone"))
        self.blur = bool(r.get("blur"))
        self.errors += r.get("errors") or []
        if r.get("fail"):
            raise ForgeError(f"live {request['op']}: {r['fail']}", "check the step, or the script it runs")
        return r

    def close(self) -> None:
        try:
            self.proc.stdin.write(b'{"op":"quit"}\n')
            self.proc.stdin.close()
            self.proc.wait(5)
        except (OSError, subprocess.TimeoutExpired):
            self.proc.kill()
            self.proc.wait(5)
        self.reader.join(2)
        self.proc.stdout.close()
        self.folder.cleanup()


def live_plan(res: Resource, options: dict, libs: list[str], framework: str | None) -> dict:
    from .staging import plan as planned
    from .staging import world

    _, found, plan = planned(str(res.path), libs, framework or options.get("framework"))
    if plan["missing"]:
        raise ForgeError(
            f"{res.name} depends on {', '.join(plan['missing'])}, not found",
            frameworks.missing_hint(plan["missing"]) or "pass --lib <folder that holds them>",
        )
    return {**world(plan, set()), "targets": {r.name: True for r in found}}  # with the convars of the server it stands in


def fill(v, size: tuple[int, int]):
    """ "$radar.x" and friends become the numbers of this screen."""
    if isinstance(v, dict):
        return {k: fill(x, size) for k, x in v.items()}
    if isinstance(v, list):
        return [fill(x, size) for x in v]
    m = re.fullmatch(r"\$radar\.([xywh])", v) if isinstance(v, str) else None
    return radar_box(*size)[m[1]] if m else v
