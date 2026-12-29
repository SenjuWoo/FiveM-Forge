"""Tables that take longer to make than to read: made once, then read back until one of the files they come from changes.

    routes = prepared("routes", [KNOWLEDGE / "intents", __file__], lambda: ...)

`sources` are files and folders (the files directly in them): their names, sizes and times are the stamp. Name the module that makes the
table too, so that a changed program makes it anew. The value may hold what marshal knows: None, numbers, text, bytes, lists, tuples,
dicts, sets and frozensets. Kept per checkout in <home>/cache/prepared; deleting that folder is always allowed.
"""
from __future__ import annotations

import marshal
import os
import sys
import zlib
from collections.abc import Callable, Iterable

from .util import PKG, home, write_bytes


def _stamp(sources: Iterable) -> list:
    out: list = [sys.hexversion]
    for source in sources:
        try:
            if os.path.isdir(source):
                with os.scandir(source) as found:
                    out.append(sorted((e.name, e.stat().st_size, e.stat().st_mtime_ns) for e in found if e.is_file()))
            else:
                s = os.stat(source)
                out.append((os.path.basename(source), s.st_size, s.st_mtime_ns))
        except OSError:
            out.append(str(source))     # not there; it is another stamp once it is
    return out


def prepared[T](name: str, sources: Iterable, make: Callable[[], T]) -> T:
    file = home() / "cache" / "prepared" / f"{name}-{zlib.crc32(str(PKG).encode()):08x}.bin"
    stamp = _stamp(sources)
    try:
        with open(file, "rb") as f:
            seen, value = marshal.loads(f.read())
        if seen == stamp:
            return value
    except (OSError, EOFError, ValueError, TypeError):
        pass    # not made yet, or by another version of Python
    value = make()
    try:
        write_bytes(file, marshal.dumps((stamp, value)))
    except OSError:
        pass    # a home nobody may write to: slower, not wrong
    return value
