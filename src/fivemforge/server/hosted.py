"""The server of a host, as the commands name it: a saved connection, or an address, or a folder that plays the server in a rehearsal."""
from __future__ import annotations

import re
import socket
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from pathlib import Path

from ..util import ForgeError
from . import connections, quote
from .sftp import Remote, folder_of, rehearsal_folder

STOP_WITHIN = 900  # seconds to wait for the server to stop


@dataclass
class Place:
    repo: Path
    base: str
    cfg: dict                    # connections.resolve
    test_dir: str | None = None

    @property
    def name(self) -> str:
        return self.cfg["name"] or self.cfg["target"]

    @property
    def said(self) -> dict:
        return {**({"connection": self.cfg["name"]} if self.cfg["name"] else {}), **({"target": self.cfg["target"]} if self.cfg["target"] else {}),
                **({"rehearsal_in": str(self.test_dir)} if self.test_dir else {})}

    def far(self, name: str, root: str) -> str:
        rel = name.removeprefix(root)
        return f"{self.base}/{rel}".replace("//", "/") if self.base else rel

    def open(self) -> Remote:
        remote = Remote(self.cfg["target"], port=self.cfg["port"], test_dir=self.test_dir, repo=self.repo)
        if not self.test_dir and self.cfg["source"] == "address":  # it let us in: worth keeping, so that the next command needs no address
            self.cfg["name"] = connections.remember(self.repo, {**self.cfg, "base": self.base}) or self.cfg["name"]
        return remote

    def option(self) -> str:
        """What a command that follows needs to mean the same server."""
        parts = [self.cfg["name"]] if self.cfg["name"] else [self.cfg["target"], "--base " + self.base] if self.cfg["target"] else []
        if self.repo != Path.cwd().resolve():
            parts.append(f"--server {quote(self.repo)}")
        if self.test_dir:
            parts += [f"--test {quote(Path(self.test_dir))}", f"--base {self.base}"]
        return " ".join(p for p in parts if p)

    def command(self, words: str) -> str:
        head, _, tail = words.partition(" ")
        if head in ("history", "pack") and self.test_dir:   # they read only what is written down here
            return f"fivemforge host {head}"
        return " ".join(x for x in ("fivemforge host", head, self.option(), tail) if x)


def place(repo_dir, target: str = "", *, base: str = "", info: str = "", port: int | None = None, test_dir: str | None = None,
          without_address: bool = False, only_name: bool = False) -> Place:
    """`only_name`: nothing is sent, the command only needs to know which server is meant."""
    repo = Path(repo_dir).resolve()
    if not repo.is_dir():
        raise ForgeError(f"no folder {repo}", "give the project folder with --server")
    cfg = connections.resolve(repo, target, base=base, info=info, port=port, allow_missing=bool(test_dir or base or without_address or only_name))
    if only_name:
        return Place(repo, cfg["base"], cfg)
    if not cfg["base"]:
        raise ForgeError("which folder of the server holds the resources? Give --base, or save the connection",
                         "it is the folder an SFTP program shows, for example /resources", next="fivemforge host connect user@host --base /resources")
    clean = folder_of(cfg["base"], test_dir)
    if test_dir and not (rehearsal_folder(test_dir, repo) / clean).is_dir():
        raise ForgeError(f"test folder {test_dir} has no '{clean}' subfolder", "create the matching remote base directory in --test")
    if cfg["info"]:
        check_info(cfg["info"])
    return Place(repo, clean, cfg, test_dir)


def check_info(url: str) -> None:
    if not re.match(r"https?://[^/\s]+", url, re.I):
        raise ForgeError(f"--info {url} is no web address", "--info http://<address>:30120/dynamic.json")


def is_running(url: str) -> bool | None:
    """True: something answers or takes the connection. False: the port is closed. None: silence, as behind a firewall, which can be either."""
    try:
        with urllib.request.urlopen(url, timeout=4):
            return True
    except urllib.error.HTTPError as e:
        e.close()
        return True  # an answer, whatever it says
    except (OSError, ValueError) as e:
        why = getattr(e, "reason", e)
        if isinstance(why, ConnectionRefusedError):
            return False
        if isinstance(why, OSError) and type(why).__name__ == "gaierror":
            raise ForgeError(f"--info {url}: no such host", "check the address, or stop the server by hand and leave --info out") from e
    at = urllib.parse.urlsplit(url)
    try:  # a server under load takes the connection long before it answers
        socket.create_connection((at.hostname, at.port or (443 if at.scheme.lower() == "https" else 80)), timeout=4).close()
        return True
    except ConnectionRefusedError:
        return False
    except (OSError, ValueError):
        return None


def wait_for_stop(url: str, within: float = STOP_WITHIN, pause: float = 5) -> None:
    end, silent = time.monotonic() + within, 0
    while True:
        up = is_running(url)
        silent = silent + 1 if up is None else 0
        if up is False or silent >= 3:
            return
        if time.monotonic() > end:
            raise ForgeError(f"the server at {url} still runs after {within / 60:.0f} minutes; nothing was uploaded", "stop it, then run the same command again")
        time.sleep(pause)
