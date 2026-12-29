"""Downloads and archives: everything that comes from outside this PC passes here.

    download(url, dest, sha)            stream to a file, continue what an earlier run began, compare the pinned checksum
    fetch_bytes(url), fetch_json(url)   a small answer in memory
    extract(archive, dest, strip=1)     zip or tar; nothing in it can write outside of dest
    github_tar(repo, commit, dest)      a repository at one commit, compared with knowledge/checksums.json

The rest of the forge calls them through `util`, which loads this module only when one of them runs.
"""
from __future__ import annotations

import gzip
import hashlib
import io
import json
import os
import re
import shutil
import tarfile
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile
import zlib
from pathlib import Path
from collections.abc import Callable

from .util import KNOWLEDGE, UA, ForgeError, home, load_json, offline, replace_retry, write_bytes

CHECKSUMS = KNOWLEDGE / "checksums.json"
GONE = (400, 401, 403, 404, 410)
BIGGEST_ANSWER = 512 << 20      # bytes of one answer in memory, after unpacking
BIGGEST_ARCHIVE = 16 << 30      # bytes an archive may become on disk
MOST_FILES = 200_000
# Names that are devices on Windows, in every folder and with every ending.
DEVICE = re.compile(r"(?:con|prn|aux|nul|conin\$|conout\$|(?:com|lpt)[0-9\u00b9\u00b2\u00b3])\s*(?:\..*)?$", re.I)

say: Callable[[str], None] | None = None    # `setup --progress` puts a printer here


# ---- downloads ---------------------------------------------------------------------------------------

def _online(url: str) -> None:
    """Stops a download in offline mode; this PC itself (a server under test) stays reachable."""
    if offline() and urllib.parse.urlsplit(url).hostname not in ("127.0.0.1", "localhost", "::1"):
        raise ForgeError(f"offline mode, not fetched: {url}", "`fivemforge config offline=` and an empty FIVEM_FORGE_OFFLINE allow downloads again")


def fetch_json(url: str, timeout: float = 40):
    return json.loads(fetch_bytes(url, timeout).decode("utf-8"))


def _read(r, limit: int) -> bytes:
    """The answer, unpacked when it came packed. A few packed kilobytes can hold gigabytes: the limit counts what comes out."""
    if r.headers.get("Content-Encoding") != "gzip":
        data = r.read(limit + 1)
    else:
        data = gzip.GzipFile(fileobj=io.BytesIO(r.read(limit + 1))).read(limit + 1)
    if len(data) > limit:
        raise ForgeError(f"the answer is larger than {limit:,} bytes", "this is not the file the forge expects; look at the address")
    return data


def fetch_bytes(url: str, timeout: float = 60, limit: int = BIGGEST_ANSWER) -> bytes:
    _online(url)
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "*/*", "Accept-Encoding": "gzip"})
    last: Exception | None = None
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return _read(r, limit)
        except urllib.error.HTTPError as e:
            last = e
            if e.code in GONE:
                break
        except (OSError, EOFError, zlib.error) as e:  # no connection, a time limit, half an answer
            last = e
        time.sleep(1.5 * (attempt + 1))
    raise ForgeError(f"download failed: {url}: {last}", "check the network; the URL may have moved (see upstreams.json)")


def _mb(size: int) -> str:
    return f"{size / 1e6:.0f}" if size > 9.5e6 else f"{size / 1e6:.1f}"


class Progress:
    """How far a download is, in a small file that `doctor` reads: a command that runs for minutes prints nothing meanwhile."""

    def __init__(self, name: str, total: int, done: int = 0):
        safe = re.sub(r"[^\w.-]", "_", name)
        self.file = folder() / f"{safe}.{os.getpid()}.{threading.get_ident()}.json"
        self.name, self.total, self.done, self.told = name, total, done, 0.0

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.file.unlink(missing_ok=True)

    def add(self, size: int) -> None:
        self.done += size
        now = time.time()
        if now - self.told < 1:
            return
        self.told = now
        try:
            write_bytes(self.file, json.dumps({"file": self.name, "bytes": self.done, "of": self.total, "at": now}).encode())
        except OSError:
            pass  # nobody can read how far it is; the download itself goes on
        if say:
            say(f"  {self.name}: {_mb(self.done)}{f' of {_mb(self.total)}' if self.total else ''} MB")


def folder() -> Path:
    return home() / "cache" / "downloading"


def running() -> list[dict]:
    """Downloads of this moment, of every process that uses this home."""
    out = []
    for f in sorted(folder().glob("*.json")) if folder().is_dir() else ():
        try:
            row = load_json(f)
            if time.time() - row["at"] > 120:   # its process is gone
                f.unlink(missing_ok=True)
                continue
        except (OSError, ValueError, KeyError):
            continue
        out.append({"file": row["file"], "mb": round(row["bytes"] / 1e6, 1), **({"percent": round(100 * row["bytes"] / row["of"])} if row["of"] else {})})
    return out


def _stream(url: str, tmp: Path, timeout: float, name: str) -> None:
    """Append to what tmp holds already. A server that knows no ranges starts from the beginning."""
    have = tmp.stat().st_size
    req = urllib.request.Request(url, headers={"User-Agent": UA, **({"Range": f"bytes={have}-"} if have else {})})
    try:
        r = urllib.request.urlopen(req, timeout=timeout)
    except urllib.error.HTTPError as e:
        if e.code != 416 or not have:
            raise
        e.close()
        tmp.write_bytes(b"")        # there is nothing behind what we have: whether it is the whole, the checksum would have said
        return _stream(url, tmp, timeout, name)
    with r:
        have = have if have and r.status == 206 else 0
        length, got = int(r.headers.get("Content-Length") or 0), 0
        with open(tmp, "ab" if have else "wb") as f, Progress(name, have + length if length else 0, have) as p:
            while chunk := r.read(1 << 18):
                f.write(chunk)
                got += len(chunk)
                p.add(len(chunk))
    if got < length:
        raise ConnectionError(f"the connection ended after {got:,} of {length:,} bytes")


def digest(path: Path, pin: str | None = None) -> str:
    """The checksum of a file, made and written like the pin it is compared with."""
    kind = pin.partition(":")[0] if pin and ":" in pin else ""
    with open(path, "rb") as f:
        return (kind and kind + ":") + hashlib.file_digest(f, kind or "sha256").hexdigest()


def _fetch(url: str, tmp: Path, sha: str | None, timeout: float, name: str) -> str:
    """The file at url in tmp, and its checksum in the form of the pin. ConnectionError when four tries did not bring it."""
    resumed, last = tmp.stat().st_size > 0, None
    for attempt in range(4):
        try:
            if sha and resumed and digest(tmp, sha) == sha:  # only the last step was missing
                return sha
            _stream(url, tmp, timeout, name)
            got = digest(tmp, sha)
            if not (sha and resumed and got != sha):
                return got
            resumed = False     # the old beginning belonged to something else: once more from nothing
            tmp.write_bytes(b"")
            continue
        except urllib.error.HTTPError as e:
            if e.code in GONE:
                raise ForgeError(f"download failed: {url}: {e}", "the file moved or needs a sign-in; check the source page") from e
            last = e
        except OSError as e:
            last = e
        if not sha:
            tmp.write_bytes(b"")
        time.sleep(2 * (attempt + 1))
    raise ConnectionError(str(last))


def download(url: str, dest: Path, sha: str | None = None, timeout: float = 60) -> dict:
    """Stream to a file beside dest, compare the pinned checksum, then rename into place.
    A pin is a SHA-256, or says what it is: "sha512:...", "sha3_256:...".

    What a broken download left behind (<name>.part) is continued by the next run, but only with a pinned checksum, which proves the
    whole. `timeout` is the longest silence of the server, not the length of the download."""
    dest = Path(dest)
    if sha and dest.is_file() and digest(dest, sha) == sha:
        return {"path": str(dest), "cached": True, "sha256": sha}
    _online(url)
    dest.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix="dl.", dir=dest.parent)
    os.close(fd)
    tmp, part = Path(name), dest.with_name(dest.name + ".part")
    if sha and part.is_file():
        replace_retry(part, tmp)    # taken by a rename: two processes never append to one file
    keep = False
    try:
        got = _fetch(url, tmp, sha, timeout, dest.name)
        if sha and got != sha:
            raise ForgeError(f"{url} does not match its pinned checksum (got {got})",
                             "do not use this file; check the upstream release before changing the pin")
        replace_retry(tmp, dest)
        return {"path": str(dest), "cached": False, "sha256": got, "bytes": dest.stat().st_size}
    except ConnectionError as e:
        keep = True
        raise ForgeError(f"download failed: {url}: {e}", "check the network and run the command again"
                         + ("; it continues where it stopped" if sha else "")) from e
    except KeyboardInterrupt:
        keep = True
        raise
    finally:
        if keep and sha and tmp.stat().st_size:
            replace_retry(tmp, part)
        tmp.unlink(missing_ok=True)


# ---- archives ----------------------------------------------------------------------------------------

def _parts(name: str) -> list[str] | None:
    """The folders and the file of a name in an archive, or None when it could write anywhere else."""
    text = name.replace("\\", "/")
    parts = [p for p in text.split("/") if p not in ("", ".")]
    for p in parts:
        # Windows drops dots and spaces at the end (".. " is ".."); a colon names a drive or a hidden stream of a file.
        if ":" in p or "\0" in p or not p.rstrip(" .") or p != p.rstrip(" ") or DEVICE.match(p):
            return None
    return None if text.startswith("/") else parts


def _entries(archive: Path):
    """(name, open(), executable) of every file in a zip or tar; folders and links are left out."""
    if zipfile.is_zipfile(archive):
        with zipfile.ZipFile(archive) as z:
            for info in z.infolist():
                if not info.is_dir():
                    yield info.filename, (lambda i=info: z.open(i)), False      # zip archives lose the mark of a program
        return
    with tarfile.open(archive) as t:
        for m in t:
            if m.isfile():
                yield m.name, (lambda m=m: t.extractfile(m)), bool(m.mode & 0o111)


def extract(archive: Path, dest: Path, strip: int = 0, biggest: int = BIGGEST_ARCHIVE, most: int = MOST_FILES) -> int:
    """Unpack a zip or tar into dest; `strip` drops leading folders. Returns the number of files.

    Refused: absolute paths, .., drive letters, hidden streams, device names, whatever would land outside of dest, more than `most`
    files or `biggest` bytes. Links are left out. After a refusal nothing of the archive stays."""
    archive, dest = Path(archive), Path(dest)
    new = not dest.exists()
    dest.mkdir(parents=True, exist_ok=True)
    base, room, written, safe = dest.resolve(), biggest, [], set()
    try:
        for name, opened, runs in _entries(archive):
            parts = _parts(name)
            if parts is None:
                raise ForgeError(f"{archive.name} holds an unsafe path: {name}", "do not unpack this archive")
            if not parts[strip:]:
                continue
            out = base.joinpath(*parts[strip:])
            if out.parent not in safe:
                if not out.parent.resolve().is_relative_to(base):   # through a link that lay there before
                    raise ForgeError(f"{archive.name} would write outside of {dest}: {name}", "do not unpack this archive")
                out.parent.mkdir(parents=True, exist_ok=True)
                safe.add(out.parent)
            if len(written) == most:
                raise ForgeError(f"{archive.name} holds more than {most:,} files", "do not unpack this archive")
            written.append(out)
            with opened() as s, open(out, "wb") as d:
                while chunk := s.read(1 << 20):
                    room -= len(chunk)
                    if room < 0:
                        raise ForgeError(f"{archive.name} becomes larger than {biggest:,} bytes", "do not unpack this archive")
                    d.write(chunk)
            if runs and os.name != "nt":
                out.chmod(0o755)
    except BaseException:
        if new:
            shutil.rmtree(dest, ignore_errors=True)
        for f in written if not new else ():
            f.unlink(missing_ok=True)
        raise
    return len(written)


def content_hash(archive: Path) -> str:
    """One hash over names and contents. GitHub packs a commit anew now and then: the bytes of the archive change, this does not."""
    rows = []
    for name, opened, _ in _entries(Path(archive)):
        with opened() as f:
            rows.append(f"{name.partition('/')[2]}\0{hashlib.file_digest(f, 'sha256').hexdigest()}\n")
    return hashlib.sha256("".join(sorted(rows)).encode()).hexdigest()


def commit_of(archive: Path) -> str:
    """The commit GitHub wrote into the head of the tar."""
    with tarfile.open(archive) as t:
        t.next()
        return str(t.pax_headers.get("comment", ""))


def github_tar(repo: str, commit: str, dest: Path) -> Path:
    """A repository at one commit, unpacked once into dest (marker file .commit)."""
    dest = Path(dest)
    mark = dest / ".commit"
    if mark.is_file() and mark.read_text(encoding="utf-8").strip() == commit:
        return dest
    dest.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".new.", dir=dest.parent) as td:    # beside dest: the last step is a rename
        arc = Path(td) / f"{repo.replace('/', '-')}.tar.gz"
        download(f"https://codeload.github.com/{repo}/tar.gz/{commit}", arc)
        said, want = commit_of(arc), load_json(CHECKSUMS)["contents"].get(f"{repo}@{commit}")
        if said != commit:
            raise ForgeError(f"{repo} answered with commit {said or 'unknown'}, asked for {commit}", "do not use it; try again later")
        if want and (got := content_hash(arc)) != want:
            raise ForgeError(f"{repo} at {commit[:12]} does not hold what it held when it was pinned (now {got})", "do not use it; report it")
        new = Path(td) / "new"
        extract(arc, new, strip=1)
        write_bytes(new / ".commit", (commit + "\n").encode())
        if dest.exists():
            replace_retry(dest, Path(td) / "old")
        replace_retry(new, dest)
    return dest
