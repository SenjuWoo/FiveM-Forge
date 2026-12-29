"""What a Windows crash dump says without symbols: the exception, the place in the program, and what else was loaded.

The layout is Microsoft's MINIDUMP_HEADER, MINIDUMP_EXCEPTION_STREAM and MINIDUMP_MODULE_LIST (minidumpapiset.h). Only these parts are read,
so a dump of hundreds of megabytes answers as quickly as a small one.
"""
from __future__ import annotations

import mmap
import re
import struct
from dataclasses import dataclass, field
from pathlib import Path

from ..util import ForgeError

EXCEPTION, MODULES = 6, 4
MODULE_SIZE = 108


@dataclass
class Module:
    base: int
    size: int
    path: str

    @property
    def name(self) -> str:
        return self.path.rsplit("\\", 1)[-1]


@dataclass
class Dump:
    time: int                   # seconds since 1970, as the header has it
    code: int = 0
    address: int = 0
    parameters: tuple = ()
    modules: list[Module] = field(default_factory=list)

    @property
    def program(self) -> str:
        return self.modules[0].name if self.modules else ""

    @property
    def module(self) -> Module | None:
        return next((m for m in self.modules if m.base <= self.address < m.base + m.size), None)

    @property
    def place(self) -> str:
        """<module>+<offset> as the window of the crash writes it: the game has its own name there, not the one of FiveM's process."""
        m = self.module
        if not m:
            return ""
        game = re.match(r"(?i)(?:FiveM|RedM)_(?:b(\d+)_)?(?:GTA|Game)Process\.exe$", m.name)
        name = f"GTA5{f'_b{game[1]}' if game[1] else ''}.exe" if game else m.name
        return f"{name}+{self.address - m.base:X}"


def read(path: Path) -> Dump:
    broken = ForgeError(f"{Path(path).name} is no crash dump, or only a part of one", "take the .dmp file as the program wrote it; a dump of 0 bytes holds nothing")
    try:
        with open(path, "rb") as f, mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as b:
            return _dump(b)
    except (struct.error, ValueError, UnicodeDecodeError) as e:
        raise broken from e


def _dump(b) -> Dump:
    magic, _, count, at, _, when = struct.unpack_from("<4sIIIII", b, 0)
    if magic != b"MDMP":
        raise ValueError("no dump")
    streams: dict[int, int] = {}
    for i in range(min(count, 1000)):
        kind, _, where = struct.unpack_from("<III", b, at + 12 * i)
        streams.setdefault(kind, where)
    out = Dump(when)
    if EXCEPTION in streams:
        start = streams[EXCEPTION] + 8                          # behind the thread and its padding
        out.code, _, _, out.address, n = struct.unpack_from("<IIQQI", b, start)
        out.parameters = struct.unpack_from(f"<{min(n, 15)}Q", b, start + 32)
    if MODULES in streams:
        start = streams[MODULES]
        for i in range(min(struct.unpack_from("<I", b, start)[0], 5000)):
            base, size, _, _, name = struct.unpack_from("<QIIII", b, start + 4 + MODULE_SIZE * i)
            out.modules.append(Module(base, size, _text(b, name)))
    if EXCEPTION not in streams and not out.modules:
        raise ValueError("nothing in it")
    return out


def _text(b, at: int) -> str:
    length = min(struct.unpack_from("<I", b, at)[0], 2000)
    return bytes(b[at + 4:at + 4 + length]).decode("utf-16-le")
