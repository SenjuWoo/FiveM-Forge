"""Reads .ytd and .ydd files directly: a few milliseconds per file, no converter, so `check` can open a whole pack.

    textures(path)  -> [Texture(name, width, height, mips, format)]
    drawables(path) -> [Drawable]; drawable.lods["high"] -> [Geometry]; geometry.vertices() -> Mesh

Writing always goes through CodeWalker XML and rage.to_bin; this module only looks. Layouts were read from CodeWalker's
source and compared with its output on 600 retail files.
"""

from __future__ import annotations

import struct
import tempfile
import zlib
from dataclasses import dataclass, field
from pathlib import Path

from .. import rage
from ..util import ForgeError

VIRTUAL, PHYSICAL = 0x50000000, 0x60000000
D3D = {
    21: "A8R8G8B8",
    22: "X8R8G8B8",
    25: "A1R5G5B5",
    28: "A8",
    32: "A8B8G8R8",
    50: "L8",
    0x31545844: "DXT1",
    0x33545844: "DXT3",
    0x35545844: "DXT5",
    0x31495441: "ATI1",
    0x32495441: "ATI2",
    0x20374342: "BC7",
}
SGA = {
    0x1C: "A8B8G8R8",
    0x57: "A8R8G8B8",
    0x41: "A8",
    0x3D: "L8",
    0x56: "A1R5G5B5",
    0x47: "DXT1",
    0x4A: "DXT3",
    0x4D: "DXT5",
    0x4E: "DXT5",
    0x50: "ATI1",
    0x53: "ATI2",
    0x62: "BC7",
    0x63: "BC7",
}
BITS = {"DXT1": 4, "ATI1": 4, "DXT3": 8, "DXT5": 8, "ATI2": 8, "BC7": 8, "A8": 8, "L8": 8, "A1R5G5B5": 16}  # others 32
SIZES = {1: 4, 2: 4, 3: 8, 5: 8, 6: 12, 7: 16, 8: 4, 9: 4, 10: 4}
SEMANTICS = [
    "Position",
    "BlendWeights",
    "BlendIndices",
    "Normal",
    "Colour0",
    "Colour1",
    "TexCoord0",
    "TexCoord1",
    "TexCoord2",
    "TexCoord3",
    "TexCoord4",
    "TexCoord5",
    "TexCoord6",
    "TexCoord7",
    "Tangent",
    "Binormal",
]
FORMATS = {1: "2e", 2: "f", 3: "4e", 5: "2f", 6: "3f", 7: "4f", 8: "4B", 9: "4B", 10: "4b"}
LODS = ("high", "medium", "low", "verylow")


@dataclass
class Texture:
    name: str
    width: int
    height: int
    mips: int
    format: str

    @property
    def bytes(self) -> int:
        """Memory of the full image with its mip chain."""
        one = self.width * self.height * BITS.get(self.format, 32) // 8
        return one * 4 // 3 if self.mips > 1 else one


@dataclass
class Shader:
    name: int  # joaat of "ped", "ped_default" ...
    file: int  # joaat of "ped.sps"
    bucket: int


@dataclass
class Mesh:
    """Columns by semantic name, one tuple per vertex, and the triangle list."""

    layout: list
    columns: dict
    indices: tuple


@dataclass
class Geometry:
    shader: int
    vertex_count: int
    triangles: int
    bones: tuple  # bone index per palette entry
    layout: list
    skinned: bool
    bone: int  # the bone a rigid model hangs on
    _read: object = field(repr=False, default=None)

    def vertices(self) -> Mesh:
        return self._read()


@dataclass
class Drawable:
    hash: int
    shaders: list
    textures: list
    lods: dict
    skeleton: bool
    box: tuple  # (min xyz, max xyz)
    bucket_masks: tuple


class Resource:
    def __init__(self, path, whole: bool = True, need: int = 0):
        self.path = Path(path)
        if not self.path.is_file():
            raise ForgeError(f"no file {self.path}", "check the path")
        head = rage.header(self.path)
        if head["kind"] == "escrowed (encrypted)":
            raise ForgeError(
                f"{self.path.name} is protected by Asset Escrow and cannot be read",
                "ask its author for the open file; escrowed files can only be used as they are",
            )
        if "version" not in head:
            raise ForgeError(
                f"{self.path.name} is {head['kind']}, not a game resource",
                "git lfs pull" if "LFS" in head["kind"] else "export it again; fivemforge asset info <file>",
            )
        self.version, self.gen9 = head["version"], head["edition"] == "enhanced"
        try:
            with open(self.path, "rb", buffering=0) as f:  # whole=False stops before the pixels: names and sizes come first
                f.seek(16)
                need, stream, self.data = need or (1 << 62 if whole else head["virtual"]), zlib.decompressobj(-15), bytearray()
                while len(self.data) < need and (part := f.read(1 << 20 if whole else 1 << 14)):
                    self.data += stream.decompress(part, min(need - len(self.data), 1 << 62))
            self.data, self.ended = bytes(self.data), stream.eof  # a file that was cut off gives what it has and no error
        except zlib.error as e:
            raise ForgeError(f"{self.path.name} is damaged: {e}", "export or download the file again") from None
        self.virtual = head["virtual"]

    def at(self, pointer: int) -> int:
        if pointer >> 28 == 5:
            return pointer & 0xFFFFFFF
        if pointer >> 28 == 6:
            return self.virtual + (pointer & 0xFFFFFFF)
        raise ForgeError(f"{self.path.name} holds a broken pointer", "export the file again")

    def unpack(self, fmt: str, offset: int) -> tuple:
        try:
            return struct.unpack_from("<" + fmt, self.data, offset)
        except struct.error:
            raise ForgeError(f"{self.path.name} ends too early", "export or download the file again") from None

    def pointers(self, offset: int) -> list[int]:
        """A list field: pointer, count, capacity; the offsets its items point to."""
        ptr, count = self.unpack("QH", offset)
        return [self.at(p) for p in self.unpack(f"{count}Q", self.at(ptr))] if ptr and count else []

    def text(self, pointer: int) -> str:
        if not pointer:
            return ""
        start = self.at(pointer)
        return self.data[start : self.data.find(b"\0", start)].decode("latin-1")


def _dictionary(r: Resource, base: int) -> list[Texture]:
    out = []
    for t in r.pointers(base + 0x30):
        name = r.text(r.unpack("Q", t + 0x28)[0])
        if r.gen9:
            width, height = r.unpack("HH", t + 0x18)
            fmt, mips = r.unpack("B", t + 0x1F)[0], r.unpack("B", t + 0x22)[0]
            out.append(Texture(name, width, height, mips, SGA.get(fmt, f"unknown {fmt}")))
        else:
            width, height = r.unpack("HH", t + 0x50)
            fmt, _, mips = r.unpack("IBB", t + 0x58)
            out.append(Texture(name, width, height, mips, D3D.get(fmt, f"unknown {fmt}")))
    return out


def textures(path) -> list[Texture]:
    r = Resource(path, whole=False)
    if r.version not in (13, 5):
        raise ForgeError(f"{r.path.name} is not a texture dictionary", "pass a .ytd file")
    return _dictionary(r, 0)


def drawables(path) -> list[Drawable]:
    r = Resource(path)
    if r.version not in (165, 159, 154):
        raise ForgeError(f"{r.path.name} is not a model dictionary", "pass a .ydd file")
    if r.gen9:  # read as its Legacy twin: the conversion keeps every vertex and index
        with tempfile.TemporaryDirectory(prefix="forge-ydd-") as td:
            twin = Path(td) / r.path.name
            rage.regen(path, twin, "gen8")
            r = Resource(twin)
    ptr, count = r.unpack("QH", 0x20)
    hashes = r.unpack(f"{count}I", r.at(ptr)) if count else ()
    return [_drawable(r, d, h) for d, h in zip(r.pointers(0x30), hashes)]


def _drawable(r: Resource, base: int, name: int) -> Drawable:
    group, skeleton = r.unpack("QQ", base + 0x10)
    box = (r.unpack("3f", base + 0x30), r.unpack("3f", base + 0x40))
    models = r.unpack("4Q", base + 0x50)
    masks = r.unpack("4I", base + 0x80)
    shaders, embedded = [], []
    if group:
        g = r.at(group)
        txd = r.unpack("Q", g + 8)[0]
        embedded = _dictionary(r, r.at(txd)) if txd else []
        for s in r.pointers(g + 0x10):
            n, bucket, file = r.unpack("I", s + 8)[0], r.unpack("B", s + 0x11)[0], r.unpack("I", s + 0x18)[0]
            shaders.append(Shader(n, file, bucket))
    lods = {}
    for lod, p in zip(LODS, models):
        if p:
            rows = [geo for m in r.pointers(r.at(p)) for geo in _model(r, m)]
            if rows:
                lods[lod] = rows
    return Drawable(name, shaders, embedded, lods, bool(skeleton), box, masks)


def _model(r: Resource, base: int) -> list[Geometry]:
    ptr, count = r.unpack("QH", base + 8)
    mapping, binding = r.unpack("QI", base + 0x20)
    shaders = r.unpack(f"{count}H", r.at(mapping)) if mapping and count else (0,) * count
    skinned, bone = bool(binding >> 8 & 0xFF), binding >> 24
    return [_geometry(r, r.at(p), s, skinned, bone) for p, s in zip(r.unpack(f"{count}Q", r.at(ptr)), shaders)] if count else []


def _geometry(r: Resource, base: int, shader: int, skinned: bool, bone: int) -> Geometry:
    vb, ib = r.unpack("Q", base + 0x18)[0], r.unpack("Q", base + 0x38)[0]
    indices, triangles, verts = r.unpack("IIH", base + 0x58)
    bone_ptr, stride, bone_count = r.unpack("QHH", base + 0x68)
    bones = r.unpack(f"{bone_count}H", r.at(bone_ptr)) if bone_ptr and bone_count else ()
    layout, read = [], None
    if vb:
        v = r.at(vb)
        stride = r.unpack("H", v + 8)[0]
        first, second, info = r.unpack("Q", v + 0x10)[0], r.unpack("Q", v + 0x20)[0], r.unpack("Q", v + 0x30)[0]
        flags, types = r.unpack("I", r.at(info))[0], r.unpack("Q", r.at(info) + 8)[0]
        kinds = [(SEMANTICS[i], types >> (4 * i) & 15) for i in range(16) if flags >> i & 1]
        layout = [k for k, _ in kinds]

        def read() -> Mesh:
            start = r.at(first or second)
            row = struct.Struct(
                "<" + "".join(FORMATS.get(t, f"{SIZES.get(t, 4)}x") for _, t in kinds) + f"{stride - sum(SIZES.get(t, 4) for _, t in kinds)}x"
            )
            rows = list(row.iter_unpack(r.data[start : start + stride * verts]))
            columns, at = {}, 0
            for name, t in kinds:
                n = len(struct.unpack("<" + FORMATS[t], bytes(SIZES[t]))) if t in FORMATS else 0
                columns[name] = [x[at : at + n] for x in rows]
                at += n
            return Mesh(layout, columns, r.unpack(f"{indices}H", r.at(r.unpack("Q", r.at(ib) + 0x10)[0])))

    return Geometry(shader, verts, triangles, bones, layout, skinned, bone, read)
