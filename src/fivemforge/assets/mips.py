"""The smaller pictures inside a .dds."""
from __future__ import annotations

import struct
from pathlib import Path

from ..rage import dds_size
from ..util import write_bytes

EIGHT = {b"DXT1", b"ATI1", b"BC4U"}                    # 8 bytes for 4x4 pixels, the others 16
KNOWN = EIGHT | {b"DXT3", b"DXT5", b"ATI2", b"BC5U"}


def cut(file, out_dir, size: tuple[int, int], name: str) -> Path | None:
    """The smaller picture that is in the file already, bit for bit: the first mips go. None when it is not there and has to be drawn."""
    data = Path(file).read_bytes()
    w, h, mips = dds_size(file)
    kind = data[84:88]
    if kind == b"DX10" and 70 <= data[128] <= 99:       # DXGI: 70-72 BC1, 73-78 BC2 and BC3, 79-81 BC4, 82-84 BC5, 94-99 BC6 and BC7
        head, block = 148, 8 if data[128] <= 72 or 79 <= data[128] <= 81 else 16
    elif kind in KNOWN:
        head, block = 128, 8 if kind in EIGHT else 16
    else:
        return None
    gone = next((n for n in range(1, mips) if (w >> n, h >> n) == size), 0)
    if not gone or mips - gone < min(size).bit_length() - 2:       # what is left has to reach a short side of 4
        return None
    sizes = [((w >> n) + 3 >> 2) * ((h >> n) + 3 >> 2) * block for n in range(gone + 1)]
    out = Path(out_dir) / f"{name.lower()}.dds"
    write_bytes(out, data[:12] + struct.pack("<III", size[1], size[0], sizes[gone]) + data[24:28] + struct.pack("<I", mips - gone) + data[32:head] + data[head + sum(sizes[:gone]):])
    return out
