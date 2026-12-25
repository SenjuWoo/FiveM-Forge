"""Game files, pictures and archives for the tests, written without the converter that reads them."""

import struct
import zlib


def png(path, width, height, pixel, alpha=False):
    """pixel(x, y) -> (r, g, b) or (r, g, b, a)"""
    raw = b"".join(b"\0" + b"".join(bytes(pixel(x, y)) for x in range(width)) for y in range(height))

    def chunk(tag, data):
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data))

    path.write_bytes(
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 6 if alpha else 2, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(raw))
        + chunk(b"IEND", b"")
    )
    return path


def dds(path, width, height, mips=None, fmt="DXT1", colour=0x07E0):
    """One flat colour: BC1, BC3 or 32 bit RGBA ("RGBA")."""
    mips = mips or max(1, min(width, height).bit_length() - 2)
    body = b""
    for i in range(mips):
        w, h = max(1, width >> i), max(1, height >> i)
        blocks = ((w + 3) // 4) * ((h + 3) // 4)
        block = struct.pack("<HHI", colour, 0, 0)
        body += bytes((40, 160, 80, 255)) * (w * h) if fmt == "RGBA" else (block if fmt == "DXT1" else b"\xff\xff" + bytes(6) + block) * blocks
    form = (
        struct.pack("<II4s5I", 32, 0x41, bytes(4), 32, 0xFF, 0xFF00, 0xFF0000, 0xFF000000)
        if fmt == "RGBA"
        else struct.pack("<II4s5I", 32, 4, fmt.encode(), 0, 0, 0, 0, 0)
    )
    head = b"DDS " + struct.pack("<7I", 124, 0x1007 | (0x20000 if mips > 1 else 0), height, width, 0, 0, mips) + bytes(44) + form
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(head + struct.pack("<5I", 0x1000 | (0x400008 if mips > 1 else 0), 0, 0, 0, 0) + body)
    return path


def psd(path, width, height, channels, packed, mode=3, transparent=False):
    """channels: one bytes object per channel, width * height long. A negative layer count marks the last one as transparency."""

    def pack(row):  # PackBits, literal runs only, plus one repeat run when the row is one value
        if len(set(row)) == 1 and 1 < len(row) <= 128:
            return bytes((257 - len(row), row[0]))
        return b"".join(bytes((len(p) - 1,)) + p for p in (row[i : i + 128] for i in range(0, len(row), 128)))

    rows = [c[y * width : (y + 1) * width] for c in channels for y in range(height)]
    if packed:
        lines = [pack(r) for r in rows]
        image = struct.pack(">H", 1) + b"".join(struct.pack(">H", len(x)) for x in lines) + b"".join(lines)
    else:
        image = struct.pack(">H", 0) + b"".join(rows)
    path.write_bytes(
        b"8BPS"
        + struct.pack(">H6xHIIHH", 1, len(channels), height, width, 8, mode)
        + struct.pack(">IIIIhH", 0, 0, 8, 4, -1 if transparent else 1, 0)
        + image
    )
    return path


def rsc7(version, virtual_pages=1, physical_pages=0, body=bytes(64)):
    """A resource header with sizes in pages of 256 KiB, and a body no model reader could use."""

    def flags(pages):
        out = 5
        for size, most, shift in ((16, 1, 4), (8, 3, 5), (4, 15, 7), (2, 63, 11), (1, 127, 17)):
            n = min(pages // size, most)
            out |= n << shift
            pages -= n * size
        return out

    pack = zlib.compressobj(9, zlib.DEFLATED, -15)
    return b"RSC7" + struct.pack("<III", version, flags(virtual_pages), flags(physical_pages)) + pack.compress(body) + pack.flush()


def rpf(tree, encryption=0x4E45504F):
    """An RPF7 archive. tree: {name: bytes or dict}. RSC7 files become resource entries, the rest deflated entries."""
    names, entries = bytearray(b"\0"), [["dir", 0, tree]]

    def name(text):
        names.extend(text.encode() + b"\0")
        return len(names) - len(text.encode()) - 1

    i = 0
    while i < len(entries):
        kind, at, node = entries[i]
        if kind == "dir":
            first, kids = len(entries), sorted(node.items())
            entries += [["dir" if isinstance(v, dict) else "file", name(k), v] for k, v in kids]
            entries[i] = ["dir", at, (first, len(kids))]
        i += 1
    names += bytes(-len(names) % 16)
    block = (16 + 16 * len(entries) + len(names) + 511) // 512
    out, table = bytearray(), bytearray()
    for kind, at, v in entries:
        if kind == "dir":
            table += struct.pack("<IIII", at, 0x7FFFFF00, *v)
            continue
        if v[:4] == b"RSC7":
            body = v
            table += struct.pack("<H", at) + len(v).to_bytes(3, "little") + (block | 0x800000).to_bytes(3, "little") + v[8:16]
        elif v[:4] == b"7FPR":
            body = v
            table += struct.pack("<H", at) + bytes(3) + block.to_bytes(3, "little") + struct.pack("<II", len(v), 0)
        else:
            c = zlib.compressobj(9, zlib.DEFLATED, -15)
            body = c.compress(v) + c.flush()
            table += struct.pack("<H", at) + len(body).to_bytes(3, "little") + block.to_bytes(3, "little") + struct.pack("<II", len(v), 0)
        body += bytes(-len(body) % 512)
        out += body
        block += len(body) // 512
    head = b"7FPR" + struct.pack("<III", len(entries), len(names), encryption) + table + names
    return head + bytes(-len(head) % 512) + out
