"""A board with a picture on its front, as a .glb: signs on a wall or on posts, and flat stickers. The front looks to -Y, the back lies at y 0."""

from __future__ import annotations

from pathlib import Path

from . import glb

THICK, POST = 0.04, 0.07


def _face(corners: list, normal: tuple, uvs=None) -> tuple:
    """Four corners, counted against the clock seen from outside, first the lower left one."""
    return corners, [normal] * 4, uvs or [(0.0, 1.0), (1.0, 1.0), (1.0, 0.0), (0.0, 0.0)]


def block(lo: tuple, hi: tuple) -> list[tuple]:
    (x1, y1, z1), (x2, y2, z2) = lo, hi
    return [
        _face([(x1, y1, z1), (x2, y1, z1), (x2, y1, z2), (x1, y1, z2)], (0.0, -1.0, 0.0)),
        _face([(x2, y2, z1), (x1, y2, z1), (x1, y2, z2), (x2, y2, z2)], (0.0, 1.0, 0.0)),
        _face([(x1, y2, z1), (x1, y1, z1), (x1, y1, z2), (x1, y2, z2)], (-1.0, 0.0, 0.0)),
        _face([(x2, y1, z1), (x2, y2, z1), (x2, y2, z2), (x2, y1, z2)], (1.0, 0.0, 0.0)),
        _face([(x1, y1, z2), (x2, y1, z2), (x2, y2, z2), (x1, y2, z2)], (0.0, 0.0, 1.0)),
        _face([(x1, y2, z1), (x2, y2, z1), (x2, y1, z1), (x1, y1, z1)], (0.0, 0.0, -1.0)),
    ]


def part(doc: glb.Doc, faces: list[tuple], material: int) -> dict:
    points, normals, uvs, triangles = [], [], [], []
    for corners, normal, spots in faces:
        n = len(points)
        points += [glb.to_gltf(c) for c in corners]
        normals += [glb.to_gltf(v) for v in normal]
        uvs += spots
        triangles += [n, n + 1, n + 2, n, n + 2, n + 3]
    return doc.primitive({"POSITION": points, "NORMAL": normals, "TEXCOORD_0": uvs}, triangles, material)


def build(path: Path, png: Path, wide: float, high: float, stand: str, glow: bool = False, clear: bool = False) -> Path:
    """stand: wall, posts or sticker."""
    doc = glb.Doc()
    picture = doc.material("picture", doc.image("picture", Path(png).read_bytes()), alpha="BLEND" if clear else "OPAQUE", glow=glow)
    low = max(1.0, 2.6 - high) if stand == "posts" else -high / 2
    x, top = wide / 2, low + high
    front = _face([(-x, -THICK, low), (x, -THICK, low), (x, -THICK, top), (-x, -THICK, top)], (0.0, -1.0, 0.0))
    if stand == "sticker":
        front = _face([(-x, -0.01, low), (x, -0.01, low), (x, -0.01, top), (-x, -0.01, top)], (0.0, -1.0, 0.0))
        parts = [part(doc, [front], picture)]
    else:
        frame = doc.material("frame", plain=(0.09, 0.09, 0.1, 1), rough=0.6)
        sides = block((-x, -THICK, low), (x, 0.0, top))[1:]
        if stand == "posts":
            for at in (-x * 0.7, x * 0.7):
                sides += block((at - POST / 2, 0.0, 0.0), (at + POST / 2, POST, top - 0.05))
        parts = [part(doc, [front], picture), part(doc, sides, frame)]
    return doc.save(path, [doc.node("sign", mesh=doc.mesh("sign", parts))])
