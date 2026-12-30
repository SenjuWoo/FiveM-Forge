"""From fbx, bvh, glb or blend to a clip dictionary: Blender reads the file, pose.py moves it onto the ped, ycd.py writes it."""
from __future__ import annotations

import json
import re
import tempfile
from pathlib import Path

from .. import blend
from ..util import ForgeError
from . import pose, rigs, ycd

SOURCES = (".fbx", ".bvh", ".glb", ".gltf", ".blend")


def load(path: Path, armature: str | None = None, clips: list[str] | None = None) -> dict:
    """What anim_source.py wrote: bones with their rest pose, and per clip the place of every bone 30 times a second."""
    if path.suffix.lower() not in SOURCES:
        raise ForgeError(f"cannot read animations from {path.name}", f"give one of {', '.join(SOURCES)}; from other programs export fbx")
    if not path.is_file():
        raise ForgeError(f"no such file: {path}", "give the animation file")
    with tempfile.TemporaryDirectory(prefix="forge-") as tmp:
        out = Path(tmp) / "source.json"
        got = blend.run("anim_source.py", {"file": str(path.resolve()), "armature": armature, "clips": clips, "out": str(out)})
        if got.get("no_armature"):
            moving = got["moving"]
            raise ForgeError(f"{path.name} holds no person: " + (f"the objects {', '.join(moving[:4])} move" if moving else "nothing in it moves"),
                             "a door, a fan or a machine becomes a prop that moves" if moving else "export the figure with its skeleton and its animation",
                             next=f'fivemforge prop animate "{path}" --out resources/<name>' if moving else "fivemforge guide animations")
        return json.loads(out.read_text(encoding="utf-8"))


def clip_name(text: str) -> str:
    """"Armature|mixamo.com|Layer0" says nothing, so callers pass the file name for such ones."""
    return re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_") or "clip"


def names(data: dict, path: Path) -> list[str]:
    """A clip per action: named after the file when there is one, else after the actions."""
    if len(data["clips"]) == 1:
        return [clip_name(path.stem)]
    out = []
    for c in data["clips"]:
        name = clip_name(re.sub(r"^(armature|rig)\|", "", c["name"], flags=re.I))
        while name in out:
            name += "_2"
        out.append(name)
    return out


def convert(data: dict, clip: dict, given: dict | None = None, loop: bool = False, move: bool = False, start: float = 0.0, end: float | None = None,
            turn: float | None = None, floor: bool = False) -> tuple[ycd.Motion, dict]:
    """One clip on the ped, and what was done to it."""
    first = round(start * ycd.FPS)
    last = len(clip["frames"]) if end is None else round(end * ycd.FPS) + 1
    frames = clip["frames"][max(first, 0):last]
    if len(frames) < 2:
        raise ForgeError(f"nothing is left of {clip['name']} between {start:g} and {end if end is not None else clip['seconds']:g} s", f"the clip has {clip['seconds']:.2f} s")
    parts = rigs.parts(data["bones"], given)
    tracks = pose.retarget(data, frames, parts)
    turned = pose.face_forward(tracks, turn)
    shift = pose.stand(tracks, floor)
    way, spun = pose.travel(tracks, move)
    note: dict = {"fingers": sorted({f for s in "LR" for f in parts[s]["fingers"]}) or "relaxed, the file has none"}
    if abs(turned) > 1:
        note["turned"] = f"{turned:.0f} degrees, so that it starts facing forward"
    if abs(shift) > 0.02 and not floor:
        note["moved_up"] = f"{shift * 100:.0f} cm, so that the lowest moment touches the ground"
    if way > 0.15 or abs(spun) > 20:
        note["travels"] = f"{way:.2f} m and turns {spun:.0f} degrees" + (", the ped goes along" if move else "; kept on the spot, --move lets the ped go along")
    if loop:
        done = pose.loop(tracks)
        note["loop"] = "fits by itself" if not done["mixed_frames"] else f"the last {done['mixed_frames']} frames were mixed into the start; they were {done['seam_degrees']:.0f} degrees apart"
    else:
        angle, off = pose.seam(tracks)
        note["loops"] = angle < 4 and off < 1.5
    return pose.motion(tracks), note
