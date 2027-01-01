"""The list of hashes in a .ydd or .ytd. The game looks a name up by halving the list, so it has to rise; in a list that does not, parts of a
ped or single textures are never found although they are in the file. All dictionaries of the game are sorted.

    unsorted(path)   -> (entries the search misses, entries), or None when the list is right
    put_right(a, b)  -> the same file with the list and its pointers in order; not one other byte of the content changes
"""
from __future__ import annotations

import struct
import zlib
from pathlib import Path

from .. import rage
from ..clothing import rsc
from ..util import ForgeError, write_bytes

KINDS = {".ydd": "models", ".ytd": "textures"}
HEAD = 0x40     # the fields of a dictionary: hashes at 0x20, items at 0x30


def _lists(r: rsc.Resource) -> tuple[int, int, int]:
    """(where the hashes stand, where the pointers stand, how many)"""
    (hashes, n), (items, m) = r.unpack("QH", 0x20), r.unpack("QH", 0x30)
    if not hashes or not items or n != m or n < 2:
        return 0, 0, 0
    return r.at(hashes), r.at(items), n


def _finds(hashes: tuple, wanted: int) -> bool:
    first, last = 0, len(hashes) - 1
    while first <= last:
        middle = (first + last) // 2
        if hashes[middle] == wanted:
            return True
        first, last = (middle + 1, last) if hashes[middle] < wanted else (first, middle - 1)
    return False


def unsorted(path) -> tuple[int, int] | None:
    path = Path(path)
    if path.suffix.lower() not in KINDS or "version" not in rage.header(path):
        return None
    r = rsc.Resource(path, whole=False, need=HEAD)
    at, _, n = _lists(r)
    if not n:
        return None
    if at + 4 * n > len(r.data):
        r = rsc.Resource(path, whole=False, need=at + 4 * n)
    hashes = r.unpack(f"{n}I", at)
    if list(hashes) == sorted(hashes):
        return None
    return sum(not _finds(hashes, h) for h in hashes), n


def repairs(files: list) -> tuple[dict, list]:
    """What asset repack can put right: file -> the function that does it, and (file, error) for what cannot be read."""
    todo, bad = {}, []
    for f in files:
        try:
            if rage.header(f)["kind"] == rage.BARE:
                todo[f] = rage.put_header
            elif unsorted(f):
                todo[f] = put_right
        except ForgeError as e:
            bad.append((f, e))
    if bad and not todo:
        raise bad[0][1]
    return todo, bad


def says(path, found: tuple[int, int]) -> str:
    missed, n = found
    what = KINDS[Path(path).suffix.lower()]
    return (f"the list of its {n} {what} is not in the order of their hashes, and the game searches it as if it were: "
            + (f"{missed} of them {'is' if missed == 1 else 'are'} in the file and never found" if missed else "some of them may never be found"))


def put_right(src, out) -> None:
    src, out = Path(src), Path(out)
    r = rsc.Resource(src)
    if not r.ended:
        raise ForgeError(f"{src.name} is damaged: its end is missing", "export or download the file again")
    at, items, n = _lists(r)
    if not n:
        raise ForgeError(f"{src.name} has no list to sort", "nothing to do")
    pairs = sorted(zip(r.unpack(f"{n}I", at), r.unpack(f"{n}Q", items)), key=lambda p: p[0])
    body = bytearray(r.data)
    struct.pack_into(f"<{n}I", body, at, *(h for h, _ in pairs))
    struct.pack_into(f"<{n}Q", body, items, *(p for _, p in pairs))
    with open(src, "rb") as f:
        head = f.read(16)
    squeeze = zlib.compressobj(9, zlib.DEFLATED, -15)
    write_bytes(out, head + squeeze.compress(bytes(body)) + squeeze.flush())
    if unsorted(out):
        raise ForgeError(f"{out.name} could not be sorted", "export it again")
