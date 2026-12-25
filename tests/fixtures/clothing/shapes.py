"""Clothing test models, made in code: simple tubes and boxes on the right part of the body. No game file is involved."""

import math

from fivemforge.clothing import images, skeleton, ydd


def tube(z0, z1, rx, ry, cx=0.0, cy=0.02, rings=8, sides=24):
    """An open tube: positions, normals, uvs, triangles; faces outwards."""
    pos, nor, uv, tri = [], [], [], []
    for r in range(rings + 1):
        for s in range(sides + 1):
            a = 2 * math.pi * s / sides + math.pi / 2  # the seam runs down the back
            pos.append((cx + rx * math.cos(a), cy + ry * math.sin(a), z0 + (z1 - z0) * r / rings))
            nor.append((math.cos(a), math.sin(a), 0.0))
            uv.append((s / sides, 1 - r / rings))
    for r in range(rings):
        for s in range(sides):
            a = r * (sides + 1) + s
            tri += [a, a + 1, a + sides + 2, a, a + sides + 2, a + sides + 1]
    return pos, nor, uv, tri


SHAPES = {
    "jbib": [dict(z0=-0.10, z1=0.45, rx=0.20, ry=0.14)],
    "lowr": [dict(z0=-0.90, z1=-0.10, rx=0.09, ry=0.10, cx=x) for x in (0.12, -0.12)],
    "feet": [dict(z0=-1.0, z1=-0.86, rx=0.06, ry=0.13, cx=x, cy=-0.02) for x in (0.16, -0.16)],
    "p_head": [dict(z0=0.70, z1=0.82, rx=0.10, ry=0.12, cy=0.0)],
}


def geometry(slot, material="cloth", heels=False, rings=8, weights="field", lift=0.0, **move):
    parts = [tube(**{**s, "rings": rings, **move}) for s in SHAPES[slot]]
    pos, nor, uv, tri = [], [], [], []
    for p, n, u, t in parts:
        tri += [i + len(pos) for i in t]
        pos, nor, uv = pos + p, nor + n, uv + u
    if slot.startswith("p_"):
        pos, nor = skeleton.to_prop(slot, pos, nor)
        return ydd.Geometry(material, pos, nor, uv, tri)
    rows = skeleton.weights(slot, pos, tri, heels) if weights == "field" else [[(38, 1.0)]] * len(pos)
    return ydd.Geometry(material, [(x, y, z + lift) for x, y, z in pos], nor, uv, tri, weights=None if weights is None else rows)


def model(path, slot="jbib", lods=("high", "medium", "low"), rings=8, **how):
    path.parent.mkdir(parents=True, exist_ok=True)
    ydd.write(path.stem.split("^")[-1], {lod: [geometry(slot, rings=max(1, rings >> i), **how)] for i, lod in enumerate(lods)}, {}, path)
    return path


def picture(path, colour=(160, 40, 40, 255), size=64):
    img = images.blank(size, size, colour)
    for i in range(size):  # a white line, so that an all-over change is visible
        img.blend(i, size // 2, (255, 255, 255), 1.0)
    path.parent.mkdir(parents=True, exist_ok=True)
    return img.save(path)
