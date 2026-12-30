"""What the parts of the vehicle command share: reading its arguments."""

from __future__ import annotations

from pathlib import Path

from ..resources import Resource, find_resources, is_resource
from ..util import ForgeError

USAGE: dict[str, str] = {}  # action -> what it does; vehicles.py fills it


def need(a, low: int, high: int | None, what: str) -> list[str]:
    if len(a.what) < low or high is not None and len(a.what) > high:
        raise ForgeError(
            f"vehicle {a.action}: {'missing' if len(a.what) < low else 'too many words:'} {what if len(a.what) < low else ' '.join(a.what[high:])}",
            USAGE[a.action],
            next="fivemforge vehicle --help",
        )
    return a.what


def resource(path: str) -> Resource:
    p = Path(path)
    if not p.exists():
        raise ForgeError(f"no folder {path}", "check the path; quote it when it has spaces")
    if not is_resource(p):
        inside = find_resources(p) if p.is_dir() else []
        raise ForgeError(
            f"{path} is not a resource",
            f"it holds {len(inside)}: {', '.join(r.name for r in inside[:6])}; name one" if inside else "a resource has an fxmanifest.lua",
        )
    return Resource(p)


def tuning(a) -> dict:
    return {
        "style": a.style,
        "drive": a.drive,
        "top": a.top_speed,
        "sprint_time": a.zero_to_100,
        "values": a.values,
        "flags": a.flags,
        "want": a.want,
    }


def mesh_options(a) -> dict:
    parts = {}
    for text in a.parts:
        for one in text.split(","):
            name, eq, part = one.rpartition("=")
            if not eq or not name.strip() or not part.strip():
                raise ForgeError(f"--parts {one!r}: expected object=part", "--parts Cube.004=boot")
            parts[name.strip()] = part.strip()
    given = {k: getattr(a, k) for k in ("forward", "up", "length", "paint", "paint2", "dials", "triangles", "texture", "directx")}
    return {**given, "parts": parts}
