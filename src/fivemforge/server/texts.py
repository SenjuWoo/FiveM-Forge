"""Two versions of a text file: the same, how far apart, and put together. Line ends never count as a change.

One editor writes CRLF, the next LF, and an upload in ASCII mode swaps them: the bytes differ, the file does not. So texts are compared and
merged with LF, and what is written keeps the line ends the file has here.
"""
from __future__ import annotations

import subprocess
import tempfile
from collections import Counter
from pathlib import Path

from ..util import NO_WINDOW, ForgeError, which

MARKERS = (b"<<<<<<< ", b">>>>>>> ")


def is_text(data: bytes) -> bool:
    return b"\x00" not in data


def normal(data: bytes) -> bytes:
    return data.replace(b"\r\n", b"\n") if is_text(data) else data


def same(a: bytes | None, b: bytes | None) -> bool:
    return a == b or a is not None and b is not None and normal(a) == normal(b)


def like(data: bytes, model: bytes) -> bytes:
    """`data` with the line ends that most lines of `model` have."""
    if not is_text(data) or model.count(b"\r\n") * 2 <= model.count(b"\n"):
        return data
    return normal(data).replace(b"\n", b"\r\n")


def distance(a: bytes, b: bytes) -> int:
    """Lines that are in one and not in the other, wherever they stand: quick, and good enough to tell which version somebody worked on."""
    x, y = Counter(normal(a).splitlines()), Counter(normal(b).splitlines())
    return (x - y).total() + (y - x).total()


def has_markers(data: bytes) -> bool:
    lines = data.splitlines()
    return all(any(x.startswith(m) for x in lines) for m in MARKERS)


def merge(base: bytes, ours: bytes, theirs: bytes) -> tuple[bytes | None, int, str]:
    """(merged, conflicts, problem). With conflicts the merged text carries diff3 markers; None when it cannot be merged."""
    exe = which("git")
    if not exe:
        raise ForgeError("git is not installed or not on PATH", "install git first")
    if not all(map(is_text, (base, ours, theirs))):
        return None, 1, "binary"
    with tempfile.TemporaryDirectory(prefix="forge-merge-") as td:
        files = []
        for name, data in (("ours", ours), ("base", base), ("theirs", theirs)):
            files.append(Path(td) / name)
            files[-1].write_bytes(normal(data))
        r = subprocess.run([exe, "merge-file", "-p", "--diff3", "-L", "local", "-L", "base", "-L", "server", *map(str, files)],
                           capture_output=True, timeout=120, creationflags=NO_WINDOW, check=False)
    if r.returncode < 0 or r.returncode > 127:
        return None, 1, r.stderr.decode("utf-8", "replace").strip()[:200] or "git merge-file failed"
    return like(r.stdout, ours), r.returncode, ""
