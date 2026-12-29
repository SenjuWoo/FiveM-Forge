"""Upload changed resource files from a git work copy to a hosted server over SFTP, in one sign-in.

Order:
  1. What `<since>` (default the tag `live`) .. HEAD changed inside resources (changes.py); `server_owned` files stay out.
  2. Wait until `--info` (/dynamic.json) stops answering, if given.
  3. One SFTP session; a password is typed into sftp itself, never stored or shown.
  4. Read every file that would be written, also the new ones. Is one neither `<since>` nor HEAD, somebody changed it there: nothing is written.
  5. Make missing folders, put every file by its whole path (never `cd`), read all back, compare the bytes.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import socket
import subprocess
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from ..util import NO_WINDOW, ForgeError, clip, which
from . import changes, connections

STOP_WITHIN = 900  # seconds to wait for the server to stop
SLOWEST = 40_000   # bytes a second a transfer may crawl along with before it counts as stuck
MANIFEST_FORMAT = "fivemforge-push-manifest/1"


def batch_manifest(root: str, entries: list[tuple[str, str, bytes]]) -> dict:
    """One manifest for a whole multi-file push: target root, paths, sizes and sha256 per file.

    `entries` is [(repo path, remote path, bytes)]. The digest covers the full sorted batch, even when
    the returned display lists are clipped for an answer; `shown_manifest` adds that clip.
    """
    files = []
    for repo_path, remote_path, data in sorted(entries, key=lambda item: item[1]):
        files.append({"path": repo_path, "remote": remote_path, "size": len(data), "sha256": hashlib.sha256(data).hexdigest()})
    total = sum(row["size"] for row in files)
    canonical = {"format": MANIFEST_FORMAT, "target_root": root,
                 "files": [[row["path"], row["remote"], row["size"], row["sha256"]] for row in files]}
    digest = hashlib.sha256(json.dumps(canonical, ensure_ascii=False, separators=(",", ":")).encode("utf-8")).hexdigest()
    return {"format": MANIFEST_FORMAT, "id": digest[:16], "sha256": digest, "root": root, "target_root": root,
            "count": len(files), "total_bytes": total, "paths": [row["path"] for row in files], "files": files,
            "summary": f"{len(files)} file(s), {total} bytes -> {root} (manifest {digest[:16]})"}


def shown_manifest(manifest: dict, most: int | None) -> dict:
    """Clip the manifest's file lists for the default answer; count, bytes and digest stay complete.

    The default answer is already compact: show at most eight manifest rows (not `most`),
    because the push plan's own `files` list repeats the same paths. `--full` passes `None`.
    """
    if not most:
        return manifest
    shown = min(most, 8)
    if len(manifest.get("files", [])) <= shown:
        return manifest
    out = dict(manifest)
    out["files"] = manifest["files"][:shown]
    out["paths"] = manifest["paths"][:shown]
    out["not_shown"] = f"{len(manifest['files']) - shown} of {len(manifest['files'])} manifest files: --full"
    return out


def _check_info(url: str) -> None:
    if not re.match(r"https?://[^/\s]+", url, re.I):
        raise ForgeError(f"--info {url} is no web address", "--info http://<address>:30120/dynamic.json")


def _is_running(url: str) -> bool | None:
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


def _wait_for_stop(url: str, within: float = STOP_WITHIN, pause: float = 5) -> None:
    end, silent = time.monotonic() + within, 0
    while True:
        up = _is_running(url)
        silent = silent + 1 if up is None else 0
        if up is False or silent >= 3:
            return
        if time.monotonic() > end:
            raise ForgeError(f"the server at {url} still runs after {within / 60:.0f} minutes; nothing was uploaded", "stop it, then run the same command again")
        time.sleep(pause)


def _find_sftp() -> str:
    if os.name == "nt":
        win_sftp = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "OpenSSH" / "sftp.exe"
        if win_sftp.is_file():
            return str(win_sftp)
    exe = which("sftp")
    if exe:
        return exe
    raise ForgeError("OpenSSH sftp client not found", "install OpenSSH Client or add sftp to PATH")


def _find_sftp_server() -> tuple[str, dict]:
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
    raise ForgeError("sftp-server not found for --test rehearsal",
                     "install Git for Windows (it brings usr/lib/ssh/sftp-server.exe), on Linux the package openssh-sftp-server")


END = "forge-end-of-block-"


def _pattern(path: str) -> str:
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

    def do(self, lines: list[str], patience: float) -> list[str]:
        """Run the lines; what sftp complained about. `patience`: seconds without a sign of life."""
        want, first = self.through + 1, len(self.said)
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
                                 "check address, port and password; leave the server stopped and run server push again")
            if time.monotonic() - self.heard > patience:
                raise ForgeError(f"no sign of life from SFTP for {patience:.0f} s", "check the connection, then run server push again: it finishes what is missing")
            time.sleep(0.02)
        return [x for x in self.said[first:] if x]

    def capture(self, lines: list[str], patience: float) -> tuple[list[str], list[str]]:
        """Run the lines and return (stdout lines, stderr complaints). Used for remote listings."""
        want, first, first_out = self.through + 1, len(self.said), len(self.out)
        self.heard = time.monotonic()
        try:
            self.p.stdin.write("\n".join([*lines, f"get {END}{want} {END}"]) + "\n")
            self.p.stdin.flush()
        except OSError:
            pass
        while self.through < want:
            if self.p.poll() is not None:
                self._threads[1].join(2)
                raise ForgeError(f"the SFTP session ended: {' '.join(x for x in self.said[-4:] if x)[:300] or 'no reason given'}",
                                 "check address, port and password; leave the server stopped and run server push again")
            if time.monotonic() - self.heard > patience:
                raise ForgeError(f"no sign of life from SFTP for {patience:.0f} s", "check the connection, then run server push again: it finishes what is missing")
            time.sleep(0.02)
        last, quiet = len(self.out), time.monotonic()
        deadline = time.monotonic() + 2.0
        while time.monotonic() < deadline:  # let the stdout reader catch up with a listing that was already written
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


ABSENT = re.compile(r"not found|no such file", re.I)


def _exchange(run: Session, stage: Path, far: dict[str, str], old: dict[str, bytes], new: dict[str, bytes], want: dict[str, bytes],
              force: bool) -> tuple[dict, list[str]]:
    """({what stands against writing}, [files that are not there as wanted afterwards])."""
    files = list(far)

    def fetch(kind: str) -> tuple[dict[str, bytes | None], list[str]]:
        size = sum(map(len, want.values()))
        said = run.do([f'get {_pattern(far[n])} {kind}{i:05d}' for i, n in enumerate(files)], 180 + size / SLOWEST)
        there = {n: stage / f"{kind}{i:05d}" for i, n in enumerate(files)}
        return {n: p.read_bytes() if p.is_file() else None for n, p in there.items()}, said

    run.do([f'lcd "{stage.as_posix()}"'], 300)  # includes the time to type a password
    before, said = fetch("before")
    strange = [x for x in said if not ABSENT.search(x)]
    foreign, missing = [], []
    for n in files:
        if before[n] is None:
            if n in old:
                missing.append(n)
        elif before[n] not in (old.get(n), new[n]):
            foreign.append(n)
    if (foreign or missing or strange) and not force:
        return {
            "error": "NOTHING UPLOADED: " + ("files on the server were changed there" if foreign else "files that should be on the server are not there" if missing
                                             else "the server could not be read"),
            **({"foreign_changes": foreign[:30]} if foreign else {}),
            **({"not_on_the_server": missing[:30]} if missing else {}),
            **({"sftp_said": strange[:5]} if strange else {}),
            "fix": "run fivemforge server sync --apply to bring those changes into the git copy, or pass --force to write over them" if foreign
            else "is --base the resources folder of this server, and --since what runs there? --force uploads them anyway" if missing
            else "check the rights of this account",
        }, files
    known = {str(Path(far[n]).parent.as_posix()) for n in files if before[n] is not None}
    folders: list[str] = []
    for n in files:
        if before[n] is None:
            up = far[n].split("/")[:-1]
            deep = n.count("/")  # only folders below the base; the base itself has to exist
            folders += [f for f in ("/".join(up[:k]) for k in range(max(1, len(up) - deep + 1), len(up) + 1)) if f not in folders and f not in known]
    for i, n in enumerate(files):
        (stage / f"put{i:05d}").write_bytes(want[n])
    run.do([*(f'mkdir "{f}"' for f in sorted(folders, key=lambda f: f.count("/"))), *(f'put put{i:05d} "{far[n]}"' for i, n in enumerate(files))],
           180 + sum(map(len, want.values())) / SLOWEST)
    after, _ = fetch("after")
    return {}, [n for n in files if after[n] != want[n]]


def push(repo_dir, target: str = "", *, base: str = "", info: str = "", port: int | None = None, since: str = "live", undo: bool = False,
         force: bool = False, test_dir: str | None = None, dry_run: bool = False, full: bool = False) -> dict:
    """Upload the changed resource files between `<since>` and HEAD, or bring back `<since>`.

    `target` may be a saved connection name, the active connection (empty), or user@host (remembered after first use).
    """
    repo = Path(repo_dir).resolve()
    if since == "working":
        raise ForgeError("server push uploads what is committed", "commit first, then --since live")
    cfg = connections.resolve_for(repo, target, base=base, info=info, port=port,
                                  allow_missing=bool(test_dir or dry_run or base), remember_used=not test_dir)
    target, base, info, port = cfg["target"], cfg["base"], cfg["info"], cfg["port"]
    if not base:
        raise ForgeError("server push needs --base <remote resources folder> or a saved connection",
                         "fivemforge server connect user@host --base /resources, or pass --base /resources")
    base = re.sub(r"/{2,}", "/", base.replace("\\", "/")).rstrip("/") or "/"
    if re.match(r"[A-Za-z]:/", base):
        raise ForgeError(f"--base {base} is a folder of this PC", "Git Bash turns /resources into such a path: write --base //resources, or --base resources when the account starts in the folder above")
    if ".." in base.split("/"):
        raise ForgeError("--base must not hold ..", "name the folder as the SFTP program shows it")
    if info:
        _check_info(info)
    if test_dir:
        there = Path(test_dir).resolve()
        if there == repo or repo in there.parents or there in repo.parents:
            raise ForgeError("refusing --test folder equal to, inside, or parent of the repository", "use a separate temp folder outside the project")
        base = base.lstrip("/")  # a rehearsal stays in its folder, also with --base /resources
        if not (there / base).is_dir():
            raise ForgeError(f"test folder {there} has no '{base}' subfolder", "create the matching remote base directory in --test")
    ch = changes.read(repo, since)
    odd = [n for n in ch.files if re.search(r'["\\\x00-\x1f]', n)]
    if ch.deleted or odd:
        raise ForgeError(
            f"{len(ch.deleted) + len(odd)} files need a hand: deleted files are not deleted on the server, and names with quotes or backslashes cannot be sent",
            f"do these by hand, commit, and set the tag: {', '.join([*ch.deleted, *odd][:10])}",
        )
    files = [n for n in ch.files if not (undo and n in ch.new)]
    inside = {n: n.removeprefix(ch.root) for n in files}
    far = {n: f"{base}/{rel}".replace("//", "/") if base else rel for n, rel in inside.items()}
    most = None if full else 40
    known = [n for n in files if n not in ch.new]
    new = changes.blobs(repo, ch.head_commit, files)
    old = changes.blobs(repo, ch.base_commit, known)
    want = old if undo else new
    manifest = shown_manifest(batch_manifest(base, [(n, far[n], want[n]) for n in files]), most)
    plan = {
        "ok": True,
        "mode": "undo" if undo else "upload",
        "since": since,
        **({"connection": cfg["name"]} if cfg.get("name") else {}),
        **({"target": target} if target else {}),
        "files": files[:most],
        "to": far[files[0]] if files else base,
        "manifest": manifest,
        **{k: v for k, v in ch.listed(full).items() if k not in ("safe_files", "deleted", "not_shown")},
        "resources": sorted({ch.resource[n] for n in files}),
        "total": len(files),
    }
    if undo and ch.new:
        plan["stays_on_the_server"] = sorted(ch.new)[:most]
        del plan["new_files"]
    if most and max(len(files), len(ch.others), len(ch.new)) > 30:
        plan["not_shown"] = "--full lists every file"
    if dry_run or not files:
        return {**plan, **({} if files else {"note": "nothing to upload"})}

    if test_dir:
        srv, env = _find_sftp_server()
        cmd, kw = [_find_sftp(), "-D", srv], {"cwd": str(there), "env": env, "creationflags": NO_WINDOW}
    else:
        if not target or target.startswith("-") or re.search(r"\s", target):
            raise ForgeError("server push needs <user@host> (or --test <folder>)", "fivemforge server push user@host --base /resources")
        cmd, kw = [_find_sftp(), "-P", str(int(port)), "-o", "ServerAliveInterval=30", target], {}
        if info:
            _wait_for_stop(info)
    stage = Path(tempfile.mkdtemp(prefix="forge-sftp-"))
    try:
        run = Session(cmd, **kw)
        try:
            against, wrong = _exchange(run, stage, {n: far[n] for n in files}, old, new, want, force)
        finally:
            run.close()
    finally:
        shutil.rmtree(stage, ignore_errors=True)
    if against:
        out = {**plan, "ok": False, "uploaded": 0, **against, "exit": 1}
        if against.get("foreign_changes"):
            who = cfg["name"] or target
            out["next"] = ("fivemforge server sync " + (who + " " if who else "") + "--apply").replace("  ", " ")
        return out
    right = len(files) - len(wrong)
    out = {**plan, "ok": not wrong, "uploaded": right, "verified": f"{right} of {len(files)} files match"}
    if wrong:
        said = [x for x in run.said if x and not ABSENT.search(x)]
        out.update({"mismatched": clip(wrong, 30)["items"], **({"sftp_said": said[-5:]} if said else {}), "exit": 1,
                    "fix": "the server holds old and new files now: run the same command again, or with --undo to go back; keep it stopped until then"})
    return out
