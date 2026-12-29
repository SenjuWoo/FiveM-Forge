"""A picture for an own station on the radio wheel.

    put(resource, "RADIO_NIGHT_FM", Path("logo.png"), "Night FM")      stream/hud.gfx and stream/hud.ytd with one more picture
    drop(resource, "RADIO_NIGHT_FM")                                   and without it again

The wheel attaches a sprite with the name of the station; hud.gfx exports one for each station of the game that has a picture. A station gets one
by four more tags at the end of those: an image that lies in hud.ytd, a shape filled with it, a sprite that shows the shape, and the name.
Both files are made from the person's own game (or from the copy the server streams already) and are never part of the forge.
"""
from __future__ import annotations

import re
import shutil
import struct
import tempfile
from pathlib import Path

from .. import rage, vanilla
from ..resources import Resource, locate
from ..util import ForgeError, save_json, shell_word, write_bytes, write_text
from . import bank, packs

SIZE = 128
IMAGE, SPRITE, EXPORT, SHAPES = 1009, 39, 56, (2, 22, 32, 83)  # tag numbers of the Flash format; 1009 is the image outside the file of its game version
INSIDE = "**/scaleform_generic.rpf/hud.*"
NAMED = re.compile(rb"RADIO_\w+")
OWN = "forge_radio_"  # how the pictures of the forge begin in hud.ytd


# ---- the display file ---------------------------------------------------------------------------------------------------------

def _start(data: bytes) -> int:
    """Where the tags begin: after signature, size, frame rectangle, rate and count."""
    if data[:3] != b"GFX" or len(data) < 30:
        raise ForgeError("this hud.gfx is packed or no display file", "take it from the game: leave it out and run this again")
    return 8 + (5 + (data[8] >> 3) * 4 + 7) // 8 + 4


def tags(data: bytes) -> list[tuple[int, int, int, int]]:
    """[(number, start of the tag, start of its body, end)]"""
    at, out = _start(data), []
    while at + 2 <= len(data):
        first, head = at, struct.unpack_from("<H", data, at)[0]
        at += 2
        size = head & 63
        if size == 63:
            size = struct.unpack_from("<I", data, at)[0]
            at += 4
        if at + size > len(data):
            raise ForgeError("this hud.gfx is cut off", "take it from the game: leave it out and run this again")
        out.append((head >> 6, first, at, at + size))
        at += size
        if head >> 6 == 0:
            break
    return out


def _tag(number: int, body: bytes) -> bytes:
    return struct.pack("<HI", number << 6 | 63, len(body)) + body


def _rect(body: bytes, at: int) -> int:
    """Bytes of a rectangle."""
    return (5 + (body[at] >> 3) * 4 + 7) // 8


def _exports(data: bytes, rows) -> dict[str, tuple[int, int]]:
    """{exported name: (its number, index of the tag)} of the radio pictures."""
    out = {}
    for i, (number, _, a, b) in enumerate(rows):
        if number == EXPORT and b - a > 5 and struct.unpack_from("<H", data, a)[0] == 1:
            name = data[a + 4:b].split(b"\0")[0]
            if NAMED.fullmatch(name) and b"WHEEL" not in name:
                out[name.decode()] = (struct.unpack_from("<H", data, a + 2)[0], i)
    return out


def _chain(data: bytes, rows, sprite: int) -> tuple[int, int, int, int] | None:
    """Indexes of sprite, shape and image tag behind an export, and the place of the image number in the shape. None: it is built otherwise."""
    by = {}
    for i, (number, _, a, b) in enumerate(rows):
        if number in (SPRITE, IMAGE, *SHAPES) and b - a >= 4:
            by[number == IMAGE, struct.unpack_from("<H", data, a)[0]] = i
    s = by.get((False, sprite))
    if s is None or rows[s][0] != SPRITE:
        return None
    _, _, a, b = rows[s]
    # sprite: number, frames, then a PlaceObject2 with flags, depth and the number of the shape
    if b - a < 11 or struct.unpack_from("<H", data, a + 4)[0] >> 6 != 26:
        return None
    shape = by.get((False, struct.unpack_from("<H", data, a + 9)[0]))
    if shape is None or rows[shape][0] not in SHAPES:
        return None
    a = rows[shape][2]
    fill = 2 + _rect(data, a + 2)           # number, bounds, then one fill: count, type, number of the image
    if data[a + fill] != 1 or data[a + fill + 1] not in (0x40, 0x41, 0x42, 0x43):
        return None
    image = by.get((True, struct.unpack_from("<H", data, a + fill + 2)[0]))
    return (s, shape, image, fill + 2) if image is not None else None


def _image(body: bytes) -> tuple[bytes, str, str, bytes]:
    """The image tag in parts: numbers in front, name, file, and what follows."""
    m = re.search(rb"[\x01-\x7f][A-Za-z_]\w+", body)
    at = m.start() if m else 0
    while m and body[at] != len(re.match(rb"[\w]*", body[at + 1:])[0]):  # the byte in front of the name is its length
        m = re.compile(rb"[\x01-\x7f][A-Za-z_]\w+").search(body, at + 1)
        at = m.start() if m else 0
    if not m:
        raise ForgeError("the pictures in this hud.gfx are stored in a way the forge does not know", "report it: a forge bug", code=3)
    n = body[at]
    k = at + 1 + n
    return body[:at], body[at + 1:k].decode("latin-1"), body[k + 1:k + 1 + body[k]].decode("latin-1"), body[k + 1 + body[k]:]


def pictures(data: bytes) -> dict[str, str]:
    """{station: name of its texture} for the stations built like the newer ones."""
    rows, out = tags(data), {}
    for name, (sprite, _) in _exports(data, rows).items():
        c = _chain(data, rows, sprite)
        if c:
            _, _, a, b = rows[c[2]]
            out[name] = _image(data[a:b])[1]
    return out


def without(data: bytes, station: str) -> bytes:
    """The file without the picture the forge gave a station; unchanged when it has none."""
    rows = tags(data)
    found = _exports(data, rows).get(station)
    c = _chain(data, rows, found[0]) if found else None
    if not c or not _image(data[rows[c[2]][2]:rows[c[2]][3]])[1].startswith(OWN):
        return data
    gone = sorted((c[0], c[1], c[2], found[1]))
    keep, at = [], 0
    for i in gone:
        keep.append(data[at:rows[i][1]])
        at = rows[i][3]
    return _sized(b"".join([*keep, data[at:]]))


def _sized(data: bytes) -> bytes:
    return data[:4] + struct.pack("<I", len(data)) + data[8:]


def added(data: bytes, station: str, texture: str) -> bytes:
    """The file with a picture for a station, built like that of one of the game's newer stations."""
    data = without(data, station)
    rows = tags(data)
    exports = _exports(data, rows)
    if station in exports:
        raise ForgeError(f"{station} has a picture of the game", "an own station needs an own name")
    chains = [(i, c) for _, (sprite, i) in exports.items() if (c := _chain(data, rows, sprite)) and _image(data[rows[c[2]][2]:rows[c[2]][3]])[1].endswith(f"_{SIZE}")]
    if not chains:
        raise ForgeError("this hud.gfx has no station picture to go by", "it is older than the stations of 2020, or rebuilt; take the one of the game: leave it out and run this again")
    s, shape, image, place = chains[-1][1]
    numbers = [struct.unpack_from("<H", data, a)[0] for number, _, a, b in rows if number in (SPRITE, IMAGE, *SHAPES, 37, 1008, 7, 34, 48, 75, 91) and b - a >= 2]
    first = max(n for n in numbers if n < 60_000) + 1
    body = {k: bytearray(data[rows[i][2]:rows[i][3]]) for k, i in (("sprite", s), ("shape", shape), ("image", image))}
    front, _, _, rest = _image(bytes(body["image"]))
    front = struct.pack("<H", first) + front[2:]
    new_image = front + bytes([len(texture)]) + texture.encode() + bytes([len(texture) + 4]) + texture.encode() + b".dds" + rest
    struct.pack_into("<H", body["shape"], 0, first + 1)
    struct.pack_into("<H", body["shape"], place, first)
    struct.pack_into("<H", body["sprite"], 0, first + 2)
    struct.pack_into("<H", body["sprite"], 9, first + 1)
    more = (_tag(IMAGE, new_image) + _tag(rows[shape][0], bytes(body["shape"])) + _tag(SPRITE, bytes(body["sprite"]))
            + _tag(EXPORT, struct.pack("<HH", 1, first + 2) + station.encode() + b"\0"))
    end = rows[max(i for _, i in exports.values())][3]  # behind the last station, in front of the code that uses them
    return _sized(data[:end] + more + data[end:])


# ---- the resource ---------------------------------------------------------------------------------------------------------------

def _streamed(folder: Path) -> list[Path]:
    """hud.gfx of every resource beside this one."""
    root = next((p for p in reversed(folder.resolve().parents) if p.name == "resources"), None)
    around = locate(str(root))[1] if root else [Resource(folder)]
    return [r.path / f for r in around for f in r.files if f.lower().rsplit("/", 1)[-1] == "hud.gfx" and "stream" in f.lower().split("/")]


def _texture(picture: Path, name: str, folder: Path) -> Path:
    if not picture.is_file():
        raise ForgeError(f"no picture {picture}", "a square .png; it is shown at 128 pixels")
    return rage.dds(picture, folder, "BC3", (SIZE, SIZE), name, mips=False)


def put(folder: Path, station: str, picture: Path) -> dict:
    folder = Path(folder)
    if not picture.is_file():
        raise ForgeError(f"no picture {picture}", "a square .png; it is shown at 128 pixels")
    have = _streamed(folder)
    if len(have) > 1:
        raise ForgeError(f"{len(have)} resources stream a hud.gfx: {', '.join(str(p) for p in have[:4])}", "the game takes one of them; remove the others first")
    gfx = have[0] if have else folder / "stream" / "hud.gfx"
    home = next(p for p in gfx.parents if (p / "fxmanifest.lua").is_file() or (p / "__resource.lua").is_file()) if have else folder
    ytd = gfx.with_suffix(".ytd")
    texture = OWN + bank.ident(station.removeprefix("RADIO_"))
    build, fresh = vanilla.about().get("build") if vanilla.ready() else None, not have
    with tempfile.TemporaryDirectory(prefix="forge-audio-") as t:
        td = Path(t)
        if fresh or not ytd.is_file():
            got = _of_the_game(td / "game")
            source, book = (got["gfx"] if fresh else gfx), got["ytd"]
        else:
            source, book = gfx, ytd
        old = source.read_bytes()
        new = added(old, station, texture)
        _texture(picture, texture, td / "dds")
        rage.set_textures(book, td / "hud.ytd", td / "dds")
        if texture not in _names(td / "hud.ytd", td / "back") or pictures(new).get(station) != texture or without(new, station) != without(old, station):
            raise ForgeError("the picture does not read back as it was written", "report it: a forge bug", code=3)
        if not fresh and MARK not in packs.note(home):  # somebody else's file: keep it as it was
            for f in (gfx, ytd):
                if f.is_file():
                    keep = home / f"{f.name}.before-forge"
                    if not keep.exists():
                        shutil.copy2(f, keep)
        write_bytes(gfx, new)
        write_bytes(ytd, (td / "hud.ytd").read_bytes())
    own = packs.note(home)
    mark = own.get(MARK, {"build": build, "made_here": fresh, "stations": []})
    mark["stations"] = sorted({*mark["stations"], station})
    own[MARK] = mark
    save_json(home / ".fivemforge.json", own, indent=2)
    write_text(home / ".forge" / ".gitignore", "*\n")
    return {"station": station, "files": [str(gfx), str(ytd)], "made_from": f"your game, build {build}" if fresh else f"the hud.gfx {home.name} streams already", "texture": f"{texture} in hud.ytd, {SIZE} x {SIZE}",
            "pictures_of_the_forge": mark["stations"], **({} if fresh else {"the_files_before": [f"{home / n}.before-forge" for n in ("hud.gfx", "hud.ytd") if (home / f"{n}.before-forge").is_file()]})}


MARK = "wheel"


def drop(folder: Path, station: str) -> dict:
    folder = Path(folder)
    for gfx in _streamed(folder):
        old = gfx.read_bytes()
        texture, new = pictures(old).get(station), without(old, station)
        if new == old:
            continue
        home = next(p for p in gfx.parents if (p / "fxmanifest.lua").is_file() or (p / "__resource.lua").is_file())
        own = packs.note(home)
        mark = own.get(MARK, {"stations": []})
        mark["stations"] = [s for s in mark["stations"] if s != station]
        if mark.get("made_here") and not mark["stations"]:
            gfx.unlink()
            gfx.with_suffix(".ytd").unlink(missing_ok=True)
            own.pop(MARK, None)
        else:
            write_bytes(gfx, new)
            ytd = gfx.with_suffix(".ytd")
            with tempfile.TemporaryDirectory(prefix="forge-audio-") as t:
                rage.set_textures(ytd, Path(t) / "hud.ytd", drop=[texture])
                write_bytes(ytd, (Path(t) / "hud.ytd").read_bytes())
            own[MARK] = mark
        save_json(home / ".fivemforge.json", own, indent=2)
        return {"station": station, "removed_from": str(gfx), "file_is_gone": not gfx.exists()}
    raise ForgeError(f"{station} has no picture made by the forge here", "nothing to take away", next=f"fivemforge audio radio list {shell_word(folder)}")


def _names(path: Path, folder: Path) -> set[str]:
    rage.get_textures(path, folder, ())
    return {p.stem.lower() for p in folder.rglob("*.dds")}


def _of_the_game(folder: Path) -> dict[str, Path]:
    rage.extract_archive(vanilla.folder() / "update" / "update.rpf", folder, INSIDE)
    got = {p.suffix[1:].lower(): p for p in folder.rglob("hud.*")}
    if not {"gfx", "ytd"} <= set(got):
        raise ForgeError("your game has no hud.gfx where it belongs", "let the launcher repair the game", next="fivemforge doctor")
    return got


def have(folder: Path) -> list[str]:
    """Names of the stations of this resource that have a picture."""
    return list((packs.note(folder).get(MARK) or {}).get("stations", []))


def stale(res: Resource) -> str | None:
    """The build a copy of the wheel graphics was made from, when the game on this computer is another one by now."""
    mark = packs.note(res.path).get(MARK) or {}
    if not mark.get("build") or not vanilla.ready():
        return None
    now = vanilla.about().get("build")
    return f"{mark['build']}, your game is {now}" if now and now != mark["build"] else None
