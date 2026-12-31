"""The OpenSSH `sftp` program, driven over its input: one sign-in, many blocks of commands.

    folder_of(base, test_dir)            the remote resources folder as it was typed, checked
    Remote(target, port=, test_dir=)     a session with a folder on this PC for its files
        .fetch({name: path})             bytes per name, None when the file is not there
        .put({name: path}, {name: bytes})
        .move([(from, to)])              for files that are put aside
        .listing(folder)                 every file below a folder

A password is typed into sftp itself; the forge never sees it. With `test_dir` the same commands go to a sftp server program that works on
a folder of this PC, so a rehearsal runs the code of the real thing.
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import tempfile
import threading
import time
from pathlib import Path

from ..util import NO_WINDOW, ForgeError, which
from . import connections

SLOWEST = 40_000   # bytes a second a transfer may crawl along with before it counts as stuck
MOST_LISTED = 50_000
END = "forge-end-of-block-"
ABSENT = re.compile(r"not found|no such file", re.I)


def folder_of(base: str, test_dir=None) -> str:
    """One remote folder, with / and without an end; a rehearsal stays in its folder, also with /resources."""
    clean = re.sub(r"/{2,}", "/", connections.unbashed(base).replace("\\", "/")).rstrip("/") or "/"
    if re.match(r"[A-Za-z]:/", clean):
        raise ForgeError(f"--base {clean} is a folder of this PC",
                         "give the folder as the SFTP program shows it, for example /resources")
    if re.search(r'["\x00-\x1f]', clean) or ".." in clean.split("/"):
        raise ForgeError("--base must not hold .., quotes or line breaks", "name the folder as the SFTP program shows it")
    return clean.lstrip("/") if test_dir else clean


def rehearsal_folder(test_dir, repo: Path | None = None) -> Path:
    there = Path(test_dir).resolve()
    if repo and (there == repo or repo in there.parents or there in repo.parents):
        raise ForgeError("refusing --test folder equal to, inside, or parent of the repository", "use a separate temp folder outside the project")
    if not there.is_dir():
        raise ForgeError(f"test folder {there} does not exist", "create the folder with resources/ inside it")
    return there


def client() -> str:
    if os.name == "nt":
        own = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "OpenSSH" / "sftp.exe"
        if own.is_file():
            return str(own)
    exe = which("sftp")
    if exe:
        return exe
    raise ForgeError("OpenSSH sftp client not found", "install OpenSSH Client or add sftp to PATH")


def test_server() -> tuple[str, dict]:
    if os.name == "nt":
        for g in (Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Git", Path(r"C:\PROGRA~1\Git")):
            srv = g / "usr" / "lib" / "ssh" / "sftp-server.exe"
            if srv.is_file():
                short = Path(r"C:\PROGRA~1\Git\usr\lib\ssh\sftp-server.exe")
                srv = short if " " in str(srv) and short.is_file() else srv
                return str(srv), {**os.environ, "PATH": str(g / "usr" / "bin") + os.pathsep + os.environ.get("PATH", "")}
    for p in ("/usr/lib/openssh/sftp-server", "/usr/libexec/openssh/sftp-server", "/usr/lib/ssh/sftp-server", "/usr/libexec/sftp-server"):
        if os.name != "nt" and Path(p).is_file():
            return p, dict(os.environ)
    exe = which("sftp-server")
    if exe:
        return exe, dict(os.environ)
    raise ForgeError("sftp-server not found for the rehearsal",
                     "install Git for Windows (it brings usr/lib/ssh/sftp-server.exe), on Linux the package openssh-sftp-server")


test_server.__test__ = False  # a name of the forge, no test


def pattern(path: str) -> str:
    """A path for `get`, which expands patterns, so that it names this file and no neighbour: what has a meaning of its own stands in brackets,
    a space or a # in quotes. Both clients read that; a quoted pattern and backslashes do not do on Windows."""
    return re.sub(r"[\s'#]+", r'"\g<0>"', re.sub(r"[\[\]*?{}]", r"[\g<0>]", path))


class Session:
    """One sftp program that is fed through its input.

    It keeps back what it says on stdout until it ends, but complains at once. So every block of commands ends with a `get` of a file that
    cannot be there: the complaint about it tells that the block is through, whatever failed in it.
    """

    def __init__(self, cmd: list[str], **kw):
        self.p = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, encoding="utf-8", errors="replace", **kw)
        self.said: list[str] = []
        self.out: list[str] = []
        self.through = 0
        self.heard = time.monotonic()
        self._threads = [threading.Thread(target=self._read, args=(s, e), daemon=True) for s, e in ((self.p.stdout, False), (self.p.stderr, True))]
        for t in self._threads:
            t.start()

    def _read(self, stream, err: bool) -> None:
        while True:
            line = stream.readline()
            if not line:
                break
            self.heard = time.monotonic()
            if err and END in line:
                self.through += 1
            elif err:
                self.said.append(line.strip())
            else:
                self.out.append(line.rstrip("\r\n"))

    def _block(self, lines: list[str], patience: float) -> None:
        want = self.through + 1
        self.heard = time.monotonic()
        try:
            self.p.stdin.write("\n".join([*lines, f"get {END}{want} {END}"]) + "\n")
            self.p.stdin.flush()
        except OSError:
            pass  # it ended: said below
        while self.through < want:
            if self.p.poll() is not None:
                self._threads[1].join(2)
                raise ForgeError(f"the SFTP session ended: {' '.join(x for x in self.said[-4:] if x)[:300] or 'no reason given'}",
                                 "check address, port and password, then run the same command again")
            if time.monotonic() - self.heard > patience:
                raise ForgeError(f"no sign of life from SFTP for {patience:.0f} s", "check the connection, then run the same command again: it finishes what is missing")
            time.sleep(0.02)

    def do(self, lines: list[str], patience: float) -> list[str]:
        """Run the lines; what sftp complained about. `patience`: seconds without a sign of life."""
        first = len(self.said)
        self._block(lines, patience)
        return [x for x in self.said[first:] if x]

    def capture(self, lines: list[str], patience: float) -> tuple[list[str], list[str]]:
        """(what it printed, what it complained about), for listings."""
        first, first_out = len(self.said), len(self.out)
        self._block(lines, patience)
        last, quiet, deadline = len(self.out), time.monotonic(), time.monotonic() + 2.0
        while time.monotonic() < deadline:  # let the reader catch up with a listing that was already written
            time.sleep(0.02)
            if len(self.out) != last:
                last, quiet = len(self.out), time.monotonic()
            elif time.monotonic() - quiet > 0.3:
                break
        return [x for x in self.out[first_out:] if x.strip()], [x for x in self.said[first:] if x]

    def close(self) -> None:
        try:
            self.p.stdin.write("bye\n")
            self.p.stdin.close()
            self.p.wait(timeout=10)
        except (OSError, ValueError, subprocess.TimeoutExpired):
            pass
        if self.p.poll() is None:
            self.p.kill()
            self.p.wait(timeout=10)
        for t in self._threads:
            t.join(2)
        for s in (self.p.stdout, self.p.stderr, self.p.stdin):
            try:
                s.close()
            except OSError:
                pass


LS_LINE = re.compile(r"^([d\-l])\S{9}[+@.]?\s+\S+\s+\S+\s+\S+\s+(\d+\s+[A-Za-z]{3}\s+\d{1,2})\s+(?:\d{1,2}:\d{2}|\d{4})\s+(.*)$")


def _ls(run, path: str) -> tuple[list[str], dict[str, str], list[str], bool]:
    lines, said = run.capture([f"ls -ln {pattern(path)}"], 60)
    dirs: list[str] = []
    files: dict[str, str] = {}
    start = path.rstrip("/") + "/"
    for line in lines:
        m = LS_LINE.match(line.strip())
        name = m.group(3).strip() if m else ""
        if not m or not name or name in (".", ".."):
            continue
        full = name if path != "/" and name.startswith(start) else start + name
        if m.group(1) == "d":
            dirs.append(full)
        elif m.group(1) == "-":
            files[full] = " ".join(m.group(2).split())
    return dirs, files, said, bool(lines)


def listing(run, base: str) -> dict[str, str]:
    """Every file below a remote folder, folder by folder, each with its size and day: another one means that somebody wrote it."""
    root = "/" + base.strip("/") if base.startswith("/") or not base else base.strip("/")
    queue, seen, out, first = [root], set(), {}, True
    while queue and len(out) < MOST_LISTED:
        folder = queue.pop(0)
        if folder in seen:
            continue
        seen.add(folder)
        dirs, files, said, answered = _ls(run, folder)
        if first and said:
            raise ForgeError(f"SFTP could not list {folder}: {said[0][:200]}", "check --base and the account's read rights")
        if first and not answered:
            raise ForgeError(f"SFTP listing of {folder} returned no output", "the SFTP program did not report its listing; a panel key lists files, too")
        first = False
        out |= dict(list(files.items())[:MOST_LISTED - len(out)])
        queue += [d for d in dirs if d not in seen]
    return out


class Remote:
    """A signed-in session and the folder on this PC its files pass through."""

    def __init__(self, target: str = "", *, port: int = 22, test_dir=None, repo: Path | None = None, batch: bool = False):
        """`batch`: a process without a window, where nobody can type a password; it ends at once instead of waiting for one."""
        if test_dir:
            there = rehearsal_folder(test_dir, repo)
            srv, env = test_server()
            cmd, kw = [client(), "-D", srv], {"cwd": str(there), "env": env, "creationflags": NO_WINDOW}
        else:
            if not target or target.startswith("-") or re.search(r"\s", target):
                raise ForgeError("no address of the server: <user@host>, or --test <folder> for a rehearsal", "fivemforge host connect user@host --base /resources")
            cmd, kw = [client(), "-P", str(int(port)), "-o", "ServerAliveInterval=30", *(["-o", "BatchMode=yes"] if batch else []), target], {"creationflags": NO_WINDOW} if batch else {}
        self.stage = Path(tempfile.mkdtemp(prefix="forge-sftp-"))
        try:
            self.run = Session(cmd, **kw)
            self.run.do([f'lcd "{self.stage.as_posix()}"'], 300)  # includes the time to type a password
        except BaseException:
            if hasattr(self, "run"):
                self.run.close()
            shutil.rmtree(self.stage, ignore_errors=True)
            raise

    def __enter__(self) -> "Remote":
        return self

    def __exit__(self, *_) -> None:
        self.close()

    def close(self) -> None:
        try:
            self.run.close()
        finally:
            shutil.rmtree(self.stage, ignore_errors=True)

    def fetch(self, far: dict[str, str], size: int = 0) -> tuple[dict[str, bytes | None], list[str]]:
        """({name: bytes, None when it is not there}, complaints other than that a file is not there)."""
        for p in self.stage.glob("got*"):
            p.unlink()
        said = self.run.do([f"get {pattern(path)} got{i:05d}" for i, path in enumerate(far.values())], 180 + size / SLOWEST) if far else []
        got = {n: self.stage / f"got{i:05d}" for i, n in enumerate(far)}
        return {n: p.read_bytes() if p.is_file() else None for n, p in got.items()}, [x for x in said if not ABSENT.search(x)]

    def folders(self, paths, below: str) -> list[str]:
        """Make the folders of these files. `below` has to exist and is not made: a mistyped base would grow a tree of its own."""
        want: dict[str, None] = {}
        start = len(below.rstrip("/").split("/")) if below else 0
        for path in paths:
            parts = path.split("/")[:-1]
            want.update(dict.fromkeys("/".join(parts[:k]) for k in range(start + 1, len(parts) + 1)))
        if want:
            return self.run.do([f'mkdir "{f}"' for f in sorted(want, key=lambda f: f.count("/"))], 180)
        return []

    def put(self, far: dict[str, str], data: dict[str, bytes]) -> list[str]:
        if not far:
            return []
        for i, n in enumerate(far):
            (self.stage / f"put{i:05d}").write_bytes(data[n])
        return self.run.do([f'put put{i:05d} "{path}"' for i, path in enumerate(far.values())], 180 + sum(len(data[n]) for n in far) / SLOWEST)

    def move(self, pairs: list[tuple[str, str]]) -> list[str]:
        return self.run.do([f'rename "{a}" "{b}"' for a, b in pairs], 180) if pairs else []

    def listing(self, folder: str) -> dict[str, str]:
        return listing(self.run, folder)
