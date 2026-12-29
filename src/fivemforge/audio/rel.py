"""The frame of a .rel file, read without the converter: a server with fifty sound resources is looked through in a blink.

    for name, kind, body in items(path)        hash of the name, type number, bytes after the type word
"""
from __future__ import annotations

import struct
from pathlib import Path

STATION_LIST, STATION, TRACK_LIST = 24, 25, 26        # type numbers inside a .dat151.rel
CAR, ZONE, RULE, ZONE_LIST, INTERIOR, ROOM = 3, 37, 38, 39, 44, 46
SOUND_SET = 32                                        # and inside a .dat54.rel
MOST = 200_000


def items(path: Path) -> list[tuple[int, int, bytes]]:
    """Everything a file defines. A file that is cut off or no .rel gives an empty list: the converter says why."""
    raw = Path(path).read_bytes()
    try:
        _, size = struct.unpack_from("<II", raw, 0)
        at = 8 + size
        names, count = struct.unpack_from("<II", raw, at)
        at += 8 + (names - 4 if count else 0)          # the length covers the count and the texts
        many = struct.unpack_from("<I", raw, at)[0]
        if many > MOST:
            return []
        out = []
        for name, start, length in struct.iter_unpack("<III", raw[at + 4:at + 4 + 12 * many]):
            out.append((name, raw[8 + start], raw[8 + start + 4:8 + start + length]))
        return out
    except (struct.error, IndexError):
        return []


def texts(path: Path) -> list[str]:
    """The bank names a .dat54.rel carries."""
    raw = Path(path).read_bytes()
    try:
        at = 8 + struct.unpack_from("<I", raw, 4)[0]
        count = struct.unpack_from("<I", raw, at + 4)[0]
        first = at + 8 + 4 * count
        return [raw[first + o:raw.index(b"\0", first + o)].decode("latin-1") for o in struct.unpack_from(f"<{count}I", raw, at + 8)]
    except (struct.error, ValueError):
        return []


def hashes(body: bytes, at: int) -> list[int]:
    """A list as it stands in the file: how many, then the hashes."""
    count = struct.unpack_from("<I", body, at)[0]
    return list(struct.unpack_from(f"<{count}I", body, at + 4)) if count * 4 <= len(body) - at - 4 else []


def station(body: bytes) -> dict:
    flags, wheel = struct.unpack_from("<II", body, 0)
    return {"flags": flags, "wheel": wheel, "genre": body[12], "name": body[14:46].split(b"\0")[0].decode("latin-1"), "lists": hashes(body, 48)}


def track_list(body: bytes) -> dict:
    """Category and the sounds of its tracks."""
    count = struct.unpack_from("<I", body, 64)[0]
    pairs = struct.unpack_from(f"<{count * 2}I", body, 68) if count * 8 <= len(body) - 68 else ()
    return {"category": body[4], "sounds": list(pairs[1::2])}


def _word(body: bytes, at: int) -> int:
    return struct.unpack_from("<I", body, at)[0] if len(body) >= at + 4 else 0


def room_name(body: bytes) -> int:
    """The room of the .ytyp an InteriorRoom is for."""
    return _word(body, 4)


def siren_set(body: bytes) -> int:
    """SirenSounds of a CarAudioSettings."""
    return _word(body, 164)


def rule_sound(body: bytes) -> int:
    """ChildSound of an AmbientRule."""
    return _word(body, 28)
