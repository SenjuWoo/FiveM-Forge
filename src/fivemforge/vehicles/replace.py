"""`vehicle replace`: a model in the place of a car of the game. The game loads the new files wherever that car appears, traffic included."""

from __future__ import annotations

from pathlib import Path

from ..util import write_text
from . import body, data, model, packs


def write(name: str, part: packs.Part, dest: Path, with_metas: bool) -> dict:
    """`with_metas` = its own driving, sound and colours, too; else the game keeps its settings and only the shape changes."""
    if part.name != name:
        part.rename(name)
    part.files = {k: v for k, v in part.files.items() if k.startswith("stream/")}
    if with_metas:
        row = data.model(name)
        part.texts, part.init["gameName"], part.init["vehicleMakeName"] = {}, row["gameName"], row["vehicleMakeName"]
        return packs.write(dest, f"{name} with another model", [part])
    before = {f.name.lower() for f in (dest / "stream").rglob("*") if f.is_file()} if dest.is_dir() else set()
    for target, path in part.files.items():
        content = path.read_bytes()
        (dest / target).parent.mkdir(parents=True, exist_ok=True)
        (dest / target).write_bytes(content)
    write_text(dest / "fxmanifest.lua", packs.manifest(f"{name} with another model", set(), False))
    return {"metas": [], "model_files": len(part.files), "stayed": sorted(before - {Path(k).name.lower() for k in part.files})}


def report(name: str, dest: Path, out: dict, with_metas: bool, notes: list[str]) -> dict:
    m = model.read(dest / f"stream/{name}.yft")
    row = data.model(name)
    notes = [*notes, *body.fits(name, m)]
    if not with_metas:
        notes = [n for n in notes if not n.startswith("handling starts")]
        notes.append("driving, sound, seats and colours stay those of the game's car; --metas gives it settings of its own")
    if out.get("stayed"):
        notes.append(f"other files that were in stream/ before are still there: {', '.join(out['stayed'][:6])}")
    found = [x for x in model.problems(m, row["type"], row["vehicleClass"]) if x["level"] != "info"]
    return {
        "path": str(dest),
        "replaces": f"every {name} ({row['label'] or name}) for everybody on the server: bought ones, parked ones, traffic",
        "files": {"metas": out["metas"], "model_files": out["model_files"]},
        **({"problems": [f"{x['level']}: {x['problem']} ({x.get('fix', '')})" for x in found]} if found else {}),
        "notes": list(dict.fromkeys(notes)),
        "next": [f"ensure {dest.name} in server.cfg, then players reconnect", f"to get the game's own {name} back, remove that line"],
    }
