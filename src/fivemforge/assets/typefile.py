"""The .ytyp keeps the size of each model a second time, and the game hides a model by that one. When a model grows, its line grows with it."""

from __future__ import annotations

import math
import shutil
import tempfile
from pathlib import Path

from .. import rage
from ..maps import edit, meta
from ..resources import is_resource
from ..util import ForgeError
from . import quoted


def follow(file: Path, box) -> list[str]:
    """Give the .ytyp files beside a changed model its new box. Returns what to tell; the old .ytyp is kept in .forge/before/."""
    file = Path(file).resolve()
    root = next((p for p in list(file.parents)[:5] if is_resource(p)), None)
    streamed = next((p for p in list(file.parents)[:5] if p.name.startswith("stream")), None)
    told, model = [], meta.name_hash(file.stem.lower())
    for types in sorted((streamed or file.parent).rglob("*.ytyp")) if root or streamed else ():
        try:
            mine = [a for a in meta.load(types)["archetypes"] if meta.name_hash(a["name"]) == model]
            if not mine:
                continue
            moving = any(a["clipDictionary"] for a in mine)
            _widen(types, model, box, root or streamed.parent)
            told.append(f"{types.name} has the new size too; the old one lies in .forge/before" + (
                "; its clip still moves by the old distances: for another size of a moving prop make it again with fivemforge prop" if moving else ""))
        except ForgeError as e:
            told.append(f"{types.name} still has the old size, so the model vanishes at the edge of the screen: {e}. fivemforge guide props")
    if not told:
        told.append("its size changed: the .ytyp that names it needs the new size, or it vanishes at the edge of the screen. "
                    "Write the model into its resource (--out <resource>/stream/<file> --force) and the forge changes the .ytyp there")
    twin = root / "stream_enhanced" / file.name if root else None
    if twin and streamed and streamed.name == "stream" and twin.is_file():
        told.append(_renew(file, twin, root))
    return told


def _renew(file: Path, twin: Path, root: Path) -> str:
    """The copy for FiveM for GTA V Enhanced, which would still show the old model."""
    with tempfile.TemporaryDirectory(prefix="forge-type-") as td:
        made = Path(td) / file.name
        try:
            rage.regen(file, made, "gen9")
            for new, old in ((made, twin), *((t, twin.with_name(t.name)) for t in file.parent.glob("*.ytyp") if twin.with_name(t.name).is_file())):
                _keep(old, root)
                shutil.copyfile(new, old)
        except ForgeError as e:
            return f"stream_enhanced/{file.name} is still the old one ({e}): fivemforge asset convert {quoted(root)} --to enhanced --force"
    return f"stream_enhanced/{file.name} was made anew from it"


def _keep(file: Path, root: Path) -> None:
    kept = root / ".forge" / "before"
    kept.mkdir(parents=True, exist_ok=True)
    n = 1
    while (copy := kept / f"{file.stem}-{n}{file.suffix}").exists():
        n += 1
    shutil.copyfile(file, copy)


def _widen(types: Path, model: int, box, root: Path) -> None:
    with tempfile.TemporaryDirectory(prefix="forge-type-") as td:
        tmp = Path(td)
        (tmp / "back").mkdir()
        names = tmp / "names.txt"
        names.write_text("\n".join(a["name"] for a in meta.load(types)["archetypes"]), encoding="utf-8")
        m = edit._source(types, names, tmp)
        for a in m["archetypes"]:
            if meta.name_hash(a["name"]) == model:
                lo, hi = box
                if a["clipDictionary"]:  # the box of a model that moves holds the whole way
                    lo, hi = tuple(map(min, lo, a["bbMin"])), tuple(map(max, hi, a["bbMax"]))
                a["bbMin"], a["bbMax"] = tuple(lo), tuple(hi)
                a["bsCentre"], a["bsRadius"] = tuple((x + y) / 2 for x, y in zip(lo, hi)), math.dist(lo, hi) / 2
        made = edit._write(m, types.name, names, tmp)
        _keep(types, root)
        shutil.copyfile(made, types)
