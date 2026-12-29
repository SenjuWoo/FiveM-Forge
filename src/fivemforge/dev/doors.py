"""The running server of a folder, as a round of `dev` needs it. forge-live answers for the server, the log of the game for the client.

A door has: root, the folder with the resources; bring() -> {} once the server has the files; state() -> {"players", "down"};
act(lines, resource) -> state of the resource, `also` names what was restarted with it; said() -> (server lines, client lines) since the last
time it was asked; pages(resource) -> what the pages of a resource reported; close(). host.py holds the one for a server at a hoster.
"""
from __future__ import annotations

import socket
from pathlib import Path

from ..server import live, livepage, process, quote
from ..util import ForgeError

QUIET = 8           # seconds at most until a resource has started and the console is quiet
DEVTOOLS = 13172


class Game:
    """The game on this PC, whichever server it is on."""

    def __init__(self):
        self.client: tuple[Path, int] | None = None

    def _game(self) -> list[str]:
        """New lines in the log of the game. A log that turns up is read from its end: what stands there is older."""
        now = live.client_mark()
        if not now:
            self.client = None
            return []
        before, self.client = self.client, now
        if not before or before[0] != now[0] or now[1] <= before[1]:
            return []
        with open(now[0], "rb") as f:
            f.seek(before[1])
            return f.read(min(now[1] - before[1], 4_000_000)).decode("utf-8", "replace").splitlines()

    def game_here(self) -> bool:
        return self.client is not None


class Local(Game):
    listens = 1.5       # seconds between two looks at the logs
    stays_up = False    # the watcher ends when the server is gone for long
    also: tuple = ()    # what fell down with a resource is found by comparing

    def __init__(self, server: Path):
        super().__init__()
        self.server = Path(server)
        self.root = self.server / "resources"
        self.restart = f"fivemforge server restart {quote(self.server)}"
        self.cursor = 0
        self.uptime = -1

    def up(self) -> bool:
        return process.state(self.server).get("phase") == "ready"

    def down(self) -> dict:
        """What goes into the answer when it is not up."""
        return {"needs": "start", "note": "the server is not running; it reads the new files when it starts", "next": f"fivemforge server start {quote(self.server)}"}

    def bring(self, name: str, folder: str, todo, players: int) -> dict:
        return {}       # the server reads the same files

    def state(self) -> dict:
        s = live.call(self.server, "status", timeout=10)
        if s.get("uptime", 0) < self.uptime:    # started again: its log begins anew
            self.cursor = 0
        self.uptime = s.get("uptime", 0)
        return {"players": int(s.get("players") or 0), "down": set(s.get("not_started") or ())}

    def act(self, lines: list[str], resource: str) -> str:
        r = live.call(self.server, "command", {"line": "\n".join(lines), "seconds": QUIET, "resource": resource}, timeout=QUIET + 30)
        return str(r.get("state") or "")

    def said(self) -> tuple[list[str], list[str]]:
        r = live.call(self.server, "log", {"cursor": self.cursor}, timeout=10)
        self.cursor = r["cursor"]
        return r["lines"], self._game()

    def pages(self, resource: str) -> list[dict]:
        """Errors of the pages, when the game runs with its developer tools open."""
        if not self.client or not _open(DEVTOOLS):
            return []
        try:
            found = livepage.ui("errors", page=f"cfx-nui-{resource}/", port=DEVTOOLS, seconds=0.5)
        except (ForgeError, OSError):
            return []
        return [{"text": e["text"], "url": e.get("url") or ""} for e in found["events"] if e["kind"] in ("error", "exception")]

    def close(self) -> dict:
        return {}


def _open(port: int) -> bool:
    """Whether something listens there. A closed port on Windows lets a plain connect wait two seconds."""
    with socket.socket() as s:
        s.settimeout(0.15)
        return s.connect_ex(("127.0.0.1", port)) == 0
