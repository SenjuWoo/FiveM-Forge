"""Pictures the forge writes for somebody to look at: made again without a question, but never over a picture of somebody else.

    path = pictures.place("sheet.png", "peds_sheet.png", force)    before the work: a file, or a folder that gets this name
    pictures.sign(path)                                            after it: a text chunk says who made it
"""
from __future__ import annotations

import re
import struct
import tempfile
import zlib
from pathlib import Path

from .util import ForgeError, write_bytes

HEAD = b"\x89PNG\r\n\x1a\n"
_BODY = b"Software\0FiveM-Forge"
_NOTE = b"FiveM-Forge"
COMMENT = b"\xff\xfe" + struct.pack(">H", len(_NOTE) + 2) + _NOTE  # the same in a .jpg
CHUNK = struct.pack(">I", len(_BODY)) + b"tEXt" + _BODY + struct.pack(">I", zlib.crc32(b"tEXt" + _BODY))
AFTER = 33  # signature and IHDR


def ours(path: Path) -> bool:
    try:
        with open(path, "rb") as f:
            head = f.read(AFTER + 200)
            return CHUNK in head or head[2:].startswith(COMMENT)
    except OSError:
        return False


def claim(path: Path, force: bool = False) -> Path:
    if path.is_dir():
        raise ForgeError(f"{path} is a folder", "name a picture file")
    if path.exists() and not force and not ours(path):
        raise ForgeError(f"{path} exists and is no picture the forge made", "another name, or --force to write over it")
    return path


def place(out, name: str, force: bool = False) -> Path:
    path = Path(out).resolve()
    if path.is_dir() or not path.suffix:
        path = path / name
    elif path.suffix.lower() != ".png":
        raise ForgeError(f"{path.name}: the picture is a .png", f"--out {path.stem}.png")
    return claim(path, force)


def folder(out, names, force: bool = False) -> Path:
    """The folder for several pictures; refused before the work when one of these names is somebody else's picture."""
    path = Path(out).resolve()
    if path.is_file() or path.suffix.lower() == ".png":
        raise ForgeError(f"{path.name} is no folder", "--out <folder>: there are several pictures")
    for n in names:
        claim(path / f"{n}.png", force)
    path.mkdir(parents=True, exist_ok=True)
    return path


def fresh(path, force: bool = False) -> Path:
    """For a sheet people paint on: never over one that is there, for nobody can see whether it was painted since."""
    path = Path(path)
    if path.exists() and not force:
        raise ForgeError(f"{path} is there already", "another name, or --force to write over it")
    return path


def signed(raw: bytes) -> bytes:
    if raw.startswith(HEAD) and CHUNK not in raw[:AFTER + 200]:
        return raw[:AFTER] + CHUNK + raw[AFTER:]
    if raw.startswith(b"\xff\xd8") and not raw[2:].startswith(COMMENT):
        return raw[:2] + COMMENT + raw[2:]
    return raw


def sign(path) -> str:
    path = Path(path)
    raw = path.read_bytes()
    if (new := signed(raw)) != raw:
        write_bytes(path, new)
    return str(path)


# ---- sheets of small pictures --------------------------------------------------------------------------------------------

TILE, LABEL, PAPER = (0x25, 0x29, 0x32), (18, 20, 26), (28, 31, 38)


def read_png(raw: bytes) -> tuple[int, int, bytes]:
    """(width, height, RGBA) of a PNG with 8 bits or a palette, without any program; ValueError for what this does not read."""
    if not raw.startswith(HEAD) or raw[12:16] != b"IHDR" or len(raw) < 33:
        raise ValueError("no PNG")
    w, h, depth, kind, _, _, laced = struct.unpack(">IIBBBBB", raw[16:29])
    per = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}.get(kind)
    if per is None or laced or not 0 < w * h <= 1 << 24 or depth != 8 and not (kind in (0, 3) and depth in (1, 2, 4)):
        raise ValueError("a kind of PNG this does not read")
    at, packed, palette, clear = 8, [], b"", b""
    while at + 8 <= len(raw):
        size, name = struct.unpack(">I4s", raw[at : at + 8])
        body = raw[at + 8 : at + 8 + size]
        if name == b"IDAT":
            packed.append(body)
        elif name == b"PLTE":
            palette = body
        elif name == b"tRNS":
            clear = body
        at += size + 12
    line, step = (w * per * depth + 7) // 8, max(1, per * depth // 8)
    try:
        flat = zlib.decompressobj().decompress(b"".join(packed), (line + 1) * h)
    except zlib.error as e:
        raise ValueError("damaged") from e
    if len(flat) < (line + 1) * h:
        raise ValueError("cut off")
    rows, up = bytearray(), bytearray(line)
    for y in range(h):
        how, row = flat[y * (line + 1)], bytearray(flat[y * (line + 1) + 1 : (y + 1) * (line + 1)])
        if how == 2:
            row = bytearray((a + b) & 255 for a, b in zip(row, up))
        elif how in (1, 3, 4):
            for i in range(line):
                a, b, c = (row[i - step], up[i], up[i - step]) if i >= step else (0, up[i], 0)
                if how == 4:
                    p = a + b - c
                    pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
                    guess = a if pa <= pb and pa <= pc else b if pb <= pc else c
                else:
                    guess = a if how == 1 else (a + b) // 2
                row[i] = (row[i] + guess) & 255
        elif how:
            raise ValueError("damaged")
        up = row
        if depth < 8:
            row = bytearray(row[i * depth // 8] >> (8 - depth - i * depth % 8) & ((1 << depth) - 1) for i in range(w))
        rows += row
    if kind == 6:
        return w, h, bytes(rows)
    out = bytearray(b"\xff" * (w * h * 4))
    if kind == 3:
        for c in range(3):
            out[c::4] = rows.translate(bytes((palette[i * 3 + c] if i * 3 + c < len(palette) else 0) for i in range(256)))
        out[3::4] = rows.translate((clear + b"\xff" * 256)[:256])
    elif kind == 2:
        for c in range(3):
            out[c::4] = rows[c::3]
    else:
        grey = rows[::per] if depth == 8 else bytes(v * 255 // ((1 << depth) - 1) for v in rows)
        for c in range(3):
            out[c::4] = grey
        if kind == 4:
            out[3::4] = rows[1::2]
    return w, h, bytes(out)


def _fitted(w: int, h: int, rgba: bytes, width: int, height: int) -> bytes:
    """Scaled into the tile and laid on its colour; a smaller tile takes the mean of up to 4 x 4 points."""
    k = min(width / w, height / h)
    wide, high = max(1, round(w * k)), max(1, round(h * k))
    left, top, out = (width - wide) // 2, (height - high) // 2, bytearray(bytes(TILE) * (width * height))
    n = max(1, min(4, round(1 / k)))
    for y in range(high):
        ys = [min(h - 1, int((y + (j + 0.5) / n) * h / high)) * w for j in range(n)]
        for x in range(wide):
            xs = [min(w - 1, int((x + (i + 0.5) / n) * w / wide)) for i in range(n)]
            spots = [(a + b) * 4 for a in ys for b in xs]
            alpha = sum(rgba[p + 3] for p in spots)
            to = ((top + y) * width + left + x) * 3
            for c in range(3):
                out[to + c] = (sum(rgba[p + c] * rgba[p + 3] for p in spots) + TILE[c] * (255 * n * n - alpha)) // (255 * n * n)
    return bytes(out)


def tile(path, width: int, height: int) -> bytes | None:
    """Any picture or .ytd as width x height RGB, fitted and laid on the tile colour; None when nothing can read it."""
    from .clothing import images
    from .util import run_proc, which

    path, ff = Path(path), which("ffmpeg")
    if ff and path.suffix.lower() != ".ytd":
        fit = (f"[1:v]scale={width}:{height}:force_original_aspect_ratio=decrease[a];"
               "[0:v][a]overlay=(W-w)/2:(H-h)/2:format=auto")
        with tempfile.TemporaryDirectory(prefix="forge-tile-") as td:
            raw = Path(td) / "tile.rgb"
            run_proc([ff, "-v", "error", "-f", "lavfi", "-i", f"color=c=0x{bytes(TILE).hex()}:s={width}x{height}:d=1", "-i", str(path),
                      "-filter_complex", fit, "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "rgb24", str(raw)], timeout=30)
            if raw.is_file() and raw.stat().st_size == width * height * 3:
                return raw.read_bytes()
    if path.suffix.lower() == ".png":
        try:
            return _fitted(*read_png(path.read_bytes()), width, height)
        except (ValueError, OSError):
            pass  # texconv knows more kinds, on Windows
    try:
        img = images.load(path, (width, height))
    except (ForgeError, OSError, StopIteration, struct.error):
        return None
    out = bytearray(width * height * 3)
    for i in range(3):
        out[i::3] = bytes((c * a + TILE[i] * (255 - a)) // 255 for c, a in zip(img.data[i::4], img.data[3::4]))
    return bytes(out)


def sheet(cells: list[dict], out: Path, title: str, cols: int, size: int, rows_of_text: int = 1) -> int:
    """cells: {picture, label, sub}. Writes the sheet and says how many of its pictures could be read."""
    from .maps.canvas import Canvas

    pad, head, bar = 10, 36, 26 if rows_of_text == 1 else 38
    cols = max(1, min(cols, len(cells)))
    rows = -(-len(cells) // cols)
    c = Canvas(cols * (size + pad) + pad, head + rows * (size + bar + pad) + pad, PAPER)
    c.text(pad, 12, title[: c.width // 12 - 1], (235, 238, 244), 2)
    read = 0
    for i, cell in enumerate(cells):
        row, col = divmod(i, cols)
        x, y = pad + col * (size + pad), head + pad + row * (size + bar + pad)
        rgb = tile(cell["picture"], size, size) if cell.get("picture") else None
        if rgb:
            read += 1
            for line in range(size):
                at = ((y + line) * c.width + x) * 3
                c.pixels[at:at + size * 3] = rgb[line * size * 3:(line + 1) * size * 3]
        else:
            c.polygon([(x, y), (x + size, y), (x + size, y + size), (x, y + size)], TILE)
            c.text(x + size // 2, y + size // 2, "unreadable" if cell.get("picture") else "no picture", (145, 152, 165), 1, centred=True)
        c.polygon([(x, y + size), (x + size, y + size), (x + size, y + size + bar), (x, y + size + bar)], LABEL)
        big = 2 if rows_of_text > 1 else 1
        c.text(x + 5, y + size + (6 if big > 1 else 9), cell["label"][: (size - 8) // (6 * big)], (255, 224, 120) if big > 1 else (220, 226, 236), big)
        if big > 1:
            c.text(x + 5, y + size + 25, cell.get("sub", "")[: (size - 8) // 6], (190, 198, 212), 1)
    c.save(out)
    sign(out)
    return read


def part(text: str | None, total: int, most: int = 48) -> tuple[int, int]:
    """--range A-B of a list, both ends included, as (first, behind the last)."""
    if not total:
        raise ForgeError("nothing matches, so there is no sheet to draw", "fewer or other search words")
    if not text:
        return 0, min(total, most)
    m = re.fullmatch(r"\s*(\d+)\s*[-:]\s*(\d+)\s*", text)
    if not m:
        raise ForgeError(f"--range {text!r} is not start-end", "example: --range 0-23")
    low, high = sorted((int(m[1]), int(m[2])))
    if low >= total:
        raise ForgeError(f"--range {text}: there are only {total}, numbered 0 to {total - 1}", f"--range {max(0, total - most)}-{total - 1}")
    return low, min(high + 1, low + most, total)
