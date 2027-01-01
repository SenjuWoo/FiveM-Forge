"""`vehicle edit`: change a finished model without a modelling program, in Blender behind the scenes, and prove what came out.

set_ = Files(Path("stream/viper.yft"))                       # the .yft with its _hi and its textures
new = change(set_, [{"do": "lower", "by": 0.05}], folder)    # writes the new files into `folder`
new["changed"], new["unasked"], new["problems"]              # compared with the old ones
"""

from __future__ import annotations

import re
import shutil
import tempfile
from dataclasses import dataclass
from pathlib import Path

from .. import blend, rage
from ..util import ForgeError
from . import convert, data, model

LAYERS = {
    "custom": "CUSTOM",
    "primary": "PRIMARY",
    "secondary": "SECONDARY",
    "pearlescent": "PEARLESCENT",
    "wheel": "WHEEL",
    "none": "DEFAULT",
    "default": "DEFAULT",
    "trim": "INTERIOR_TRIM",
    "interior": "INTERIOR_TRIM",
    "interior_trim": "INTERIOR_TRIM",
    "dash": "INTERIOR_DASH",
    "dashboard": "INTERIOR_DASH",
    "interior_dash": "INTERIOR_DASH",
}
GLASS = {
    "normal": "CAR_GLASS_MEDIUM",
    "weak": "CAR_GLASS_WEAK",
    "strong": "CAR_GLASS_STRONG",
    "bulletproof": "CAR_GLASS_BULLETPROOF",
    "opaque": "CAR_GLASS_OPAQUE",
}
# what a job is expected to change in model.summary(); anything else is reported
TOUCHES = {
    "scale": {"size_m", "wheel"},
    "lower": {"size_m"},
    "track": {"size_m"},
    "wheels": {"wheel", "size_m", "materials", "paint", "triangles"},
    "remove": {"triangles", "collision", "materials", "paint", "windows", "size_m"},
    "part": {"triangles", "collision", "materials", "paint", "bones", "extras", "sirens", "size_m", "windows"},
    "bone": {"bones", "extras", "sirens"},
    "paint": {"paint", "materials"},
    "glass": {"windows"},
    "script": {"triangles", "collision", "materials", "paint", "bones", "size_m", "windows", "extras", "sirens"},
}


@dataclass
class Files:
    main: Path
    textures: Path | None = None  # a dictionary with another name than the model

    def __post_init__(self):
        self.main = Path(self.main)
        self.main = self.main.with_name(re.sub(r"_hi\.yft$", ".yft", self.main.name)) if not self.main.name.lower().startswith("_hi") else self.main
        if not self.main.is_file():
            raise ForgeError(f"no file {self.main}", "check the path; name the .yft of the vehicle, not its _hi")
        head = rage.header(self.main)
        if head["kind"] != "yft":
            raise ForgeError(
                f"{self.main.name} is {head['kind']}",
                "only the author of an escrowed file can change it" if "escrow" in head["kind"] else "a vehicle model is a .yft",
            )
        self.edition = head.get("edition")

    @property
    def name(self) -> str:
        return self.main.stem

    def beside(self, tail: str) -> Path | None:
        p = self.main.with_name(f"{self.name}{tail}")
        return p if p.is_file() else None

    @property
    def hi(self):
        return self.beside("_hi.yft")

    @property
    def ytd(self):
        return self.textures or self.beside(".ytd")


def read_vector(text: str, what: str) -> list:
    """x,y,z in metres; z can be the word `top`: on the car at that place, whose height differs by half a metre between cars."""
    x, _, z = text.rpartition(",")
    on_top = z.strip().lower() == "top"
    try:
        out = [float(v) for v in (x if on_top else text).split(",")]
    except ValueError:
        out = []
    if len(out) != 3 - on_top or max(map(abs, out)) > 60:
        raise ForgeError(
            f"{what} {text!r}: expected x,y,z in metres",
            "x to the right, y to the front, z up, from the middle of the car: 0,-1.9,0.6; or 0,-1.9,top for on the car at that place",
        )
    return [*out, "top"] if on_top else out


def metres(text: str, what: str) -> float:
    """0.05, 5cm, 50mm or 2in as metres."""
    m = re.fullmatch(r"\s*([+-]?\d*\.?\d+)\s*(m|cm|mm|in|inch|inches|\")?\s*", text.lower().replace(",", "."))
    if not m:
        raise ForgeError(f"{what} {text!r} is not a length", f"{what} 0.05, or {what} 5cm")
    value = float(m[1]) * {"cm": 0.01, "mm": 0.001, "in": 0.0254, "inch": 0.0254, "inches": 0.0254, '"': 0.0254}.get(m[2] or "m", 1)
    if abs(value) > 0.6:
        raise ForgeError(f"{what} {text!r} is {value:g} metres", f"lengths are in metres: {what} 0.05 is 5 cm")
    return value


def unpack(files: Files, room: Path) -> None:
    """XML and textures as Sollumz wants them: folder/x.yft.xml and folder/x/*.dds."""
    room.mkdir(parents=True, exist_ok=True)
    wanted = [f for f in (files.main, files.hi, files.ytd) if f]
    for f, plain in zip(wanted, rage.legacy_copies(wanted, room / "gen8")):
        if f == files.ytd:
            for folder in (room / files.name, room / f"{files.name}_hi"):
                rage.get_textures(plain, folder)
        else:
            rage.to_xml(plain, room / f"{f.name}.xml", tex=room / f.stem)


def ask(script: str, job: dict) -> dict:
    """Run one of the scripts that open a finished vehicle. What it says about the wish becomes the answer; anything else is a bug and keeps its trace."""
    try:
        return blend.run(script, {**job, "look": data.table("look")}, timeout=1800)
    except ForgeError as e:
        m = re.fullmatch(re.escape(script) + r": ValueError: (.*)", str(e), re.S)
        if not m:
            raise
        what, _, rest = m[1].partition(". ")
        raise ForgeError(what, rest or "nothing was changed") from None


def pack(xml: Path, out: Path, tex: Path | None = None, original: Path | None = None) -> None:
    rage.draw_masks(xml)
    r = rage.to_bin(xml, out, **({"tex": tex} if tex else {}))
    if r.get("not_imported"):
        raise ForgeError(
            f"{out.name}: the converter ignored {', '.join(map(str, r['not_imported'][:4]))}", "nothing was written; report it: a forge bug", code=3
        )
    if original:
        rage.like(original, out)


def add_textures(ytd: Path | None, out: Path, rows: dict[str, dict], folder: Path, more: Path | None = None) -> None:
    """The old dictionary with the new pictures in it. `more` = a folder with finished .dds."""
    with tempfile.TemporaryDirectory(prefix="forge-ytd-") as t:
        room = Path(t)
        dds = more or room / "dds"
        dds.mkdir(parents=True, exist_ok=True)
        for name, row in rows.items():
            rage.dds(folder / row["file"], dds, fmt=convert.encoding(name, row), name=name)
        plain = rage.legacy_copies([ytd], room / "gen8")[0] if ytd else None
        rage.set_textures(plain, out, dds)
        lost = {n.lower() for n in rows} - set(model.textures(out))
        if lost:
            raise ForgeError(f"{out.name}: textures were lost: {', '.join(sorted(lost)[:6])}", "report it: a forge bug", code=3)
        if ytd:
            rage.like(ytd, out)


def change(files: Files, jobs: list[dict], out: Path, texture: int = 1024) -> dict:
    """Do the jobs of blender/vehicle_edit.py and write x.yft, x_hi.yft and x.ytd into `out`."""
    before, hi = model.read(files.main), model.read(files.hi) if files.hi else None
    with tempfile.TemporaryDirectory(prefix="forge-edit-") as t:
        room = Path(t)
        unpack(files, room / "in")
        jobs = [dict(j) for j in jobs]
        lent = None
        for i, job in enumerate(jobs):
            if job["do"] == "wheels" and str(job["file"]).lower().endswith(".yft"):
                lent = Files(Path(job["file"]))
                unpack(lent, room / f"wheels{i}")
                job |= {"folder": str(room / f"wheels{i}"), "name": lent.name}
            elif job.get("file"):
                job["file"] = str(Path(job["file"]).resolve())
        said = ask("vehicle_edit.py", {"folder": str(room / "in"), "name": files.name, "out": str(room / "made"), "texture": texture, "jobs": jobs})
        made = [room / "made" / f"{f.name}.xml" for f in (files.main, files.hi) if f]
        if gone := [x.name for x in made if not x.is_file()]:
            raise ForgeError(
                f"Sollumz did not write {', '.join(gone)}", "; ".join(said.get("blender_warnings", [])[:4]) or "report it: a forge bug", code=3
            )
        new = room / "new"
        for x, old in zip(made, (f for f in (files.main, files.hi) if f)):
            pack(x, new / old.name, room / "in" / old.stem, old)
        lend = []
        if lent and lent.ytd and said["uses"]:  # textures of the borrowed wheel; what neither car has lies in the game's shared dictionaries
            have = set(model.textures(files.ytd)) if files.ytd else set()
            there = set(model.textures(lent.ytd))
            lend = [u for u in said["uses"] if u.lower() in there - have]
            if lend:
                rage.get_textures(rage.legacy_copies([lent.ytd], room / "gen8w")[0], room / "lent", only=lend)
        if said["textures"] or lend:
            add_textures(
                files.ytd,
                new / (files.ytd.name if files.ytd else f"{files.name}.ytd"),
                said["textures"],
                room / "made",
                room / "lent" if lend else None,
            )
        after = model.read(new / files.main.name)
        close = model.read(new / files.hi.name) if files.hi else None
        out.mkdir(parents=True, exist_ok=True)
        written = []
        for p in sorted(new.glob("*.y*")):
            shutil.copyfile(p, out / p.name)
            written.append(p.name)
    changed, unasked = differences(model.summary(before, hi), model.summary(after, close), jobs)
    asked = {p.lower() for j in jobs if j["do"] == "remove" for p in j["parts"]}
    old = {p["problem"] for p in model.problems(before, model.type_of(before))}
    fresh = [p for p in model.problems(after, model.type_of(before)) if p["problem"] not in old and p["level"] != "info"]
    notes = list(said["notes"])
    if asked & set(before.bones):
        notes.append("the bones of parts that were taken away stay: scripts may look for them, and nothing hangs on them")
    log = [w for w in said.get("blender_warnings", []) if "PyMateria" not in w and "texture" not in w.lower()]
    return {
        "files": written,
        "done": said["said"],
        "changed": changed,
        "unasked": unasked,
        "problems": fresh,
        "notes": notes + log[:4],
        "wheel": said["wheel"],
        "sirens": sum(bool(re.fullmatch(r"siren\d+", b)) for b in after.bones),
    }


def differences(a: dict, b: dict, jobs: list[dict]) -> tuple[dict, dict]:
    """What is different, split into what the wish explains and what nobody asked for."""
    fine = {"textures"}.union(*(TOUCHES[j["do"]] for j in jobs))
    out, odd = {}, {}
    for k in dict.fromkeys([*a, *b]):
        x, y = a.get(k), b.get(k)
        if x == y or _close(x, y):
            continue
        if isinstance(x, dict) and isinstance(y, dict):
            keys = [n for n in dict.fromkeys([*x, *y]) if not _close(x.get(n), y.get(n))]
            x, y = {n: x.get(n) for n in keys}, {n: y.get(n) for n in keys}
        (out if k in fine else odd)[k] = {"was": x, "is": y}
    return out, odd


def _close(x, y) -> bool:
    """Numbers that went through a converter differ in the last digits."""
    if isinstance(x, dict) and isinstance(y, dict):
        return x.keys() == y.keys() and all(_close(x[k], y[k]) for k in x)
    if isinstance(x, (int, float)) and isinstance(y, (int, float)):
        return abs(x - y) <= max(0.011, 0.015 * abs(x)) if isinstance(x, float) or isinstance(y, float) else x == y
    return x == y
