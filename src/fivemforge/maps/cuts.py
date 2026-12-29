"""map cut: openings in buildings of the game or in a model file, without an interior behind them, and houses that go as a whole.

    build([{"at": (100.0, -200.0, 30.0), "width": 2.0, "height": 2.3, "sill": 0.0, "depth": 1.0, "heading": None}], "resources/abc_hole")
    in_file("wall.ydr", [{"at": (0, 0, 0), "heading": 90, ...}], "wall_open.ydr")

Places are of the world for a building of the game, and of the model for a file.
"""
from __future__ import annotations

import contextlib
import shutil
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

from .. import rage
from ..util import ForgeError, load_json, save_json, write_text
from . import carve, cutmodel, cutsolid, lot
from .holes import Cutter, Hole, in_the_way, refuse_interior, verify
from .package import RECORD, Out, clean_name, only
from .pull import LARGEST, House, NoHouse, earth
from .site import Site, Work

FIELDS = ("at", "heading", "width", "height", "sill", "depth")
ABOVE = 1.5  # metres over the ground: from here on the height given is that of the opening, a window of an upper floor


def read(path: Path, size: dict) -> list[dict]:
    """Openings out of a json list; what a row leaves out comes from the options."""
    if not path.is_file():
        raise ForgeError(f"no file {path}", 'a json list: [{"at": [x, y, z], "width": 1.4, "height": 2.3, "sill": 0.9, "heading": 90}]')
    rows = load_json(path)
    if not isinstance(rows, list) or not rows:
        raise ForgeError(f"{path.name} is no list of openings", '[{"at": [x, y, z], "width": 1.4, "height": 2.3}]')
    out = []
    for i, r in enumerate(rows):
        only(r, FIELDS, f"opening {i + 1}")
        at = r.get("at")
        if not (isinstance(at, list) and len(at) == 3 and all(isinstance(c, (int, float)) for c in at)):
            raise ForgeError(f"opening {i + 1}: `at` is {at!r}", "[x, y, z] in the world")
        out.append({"heading": None, **size, **r, "at": tuple(at)})
    return out


def _hole(site: Site, r: dict) -> tuple[Hole, list, str]:
    ground = site.ground(*r["at"])
    high = r["sill"] <= 0 and ground is not None and r["at"][2] - ground > ABOVE
    wall = site.wall(r["at"], r["width"], r["height"], r["heading"], sill=r["sill"], hang=high)
    f = wall.frame
    return Hole(f.foot, f.heading, r["width"], r["height"], back=min(0.25, r["depth"]), depth=r["depth"], door=r["sill"] <= 0 and not high), wall.notes, \
        wall.models[0] if wall.models else "unknown"


def _sites(rows: list[dict], work: Work):
    for r in rows:
        site = Site(r["at"], work, max(9.0, r["width"] + 4, r["depth"] + 4))
        yield site, *_hole(site, r)


def look(rows: list[dict]) -> dict:
    with Work() as work:
        return {"openings": [{"building": building, "at": [round(c, 2) for c in h.foot], "looks": round(h.heading, 1), "size": [h.width, h.height],
                              **({"goes_away": goes} if (goes := in_the_way(site, [h])) else {}),
                              **({"notes": notes} if notes else {})} for site, h, notes, building in _sites(rows, work)]}


def build(rows: list[dict], out, *, name: str | None = None, edition: str = "legacy", keep_xml=None, force: bool = False) -> dict:
    root = Path(out).resolve()
    with Work() as work:
        pack = Out(root, clean_name(name or root.name), edition, keep_xml, force)
        cutter, done, told = Cutter(work, pack), [], []
        for site, hole, notes, building in _sites(rows, work):
            site.seen  # noqa: B018  as it was before the first cut
            refuse_interior(site, [hole.job().volume])
            changed = cutter.cut(site, [hole])
            if "models" not in changed:
                raise ForgeError(f"nothing was cut at {[round(c, 1) for c in hole.foot]}", "no model of the game stands there; a point before the wall of a building")
            done.append((site, hole))
            told.append({"building": building, "at": [round(c, 2) for c in hole.foot], "looks": round(hole.heading, 1),
                         **changed, "notes": [*notes, *changed.get("notes", [])]})
        cutter.finish()
        written = pack.write()
        record = pack.record()
        record["cut"] = [{"at": list(h.foot), "heading": h.heading, "height": h.height} for _, h in done]  # `map view --world` looks here
        save_json(root / RECORD, record, indent=1)
        proof = [verify(site, [hole], root / "stream") for site, hole in done]
    wrong = [f"opening {i}: {what}: {text}" for i, tests in enumerate(proof, 1) for what, text in tests.items() if text != "ok"]
    return {"openings": told, "walked_through": {what: all(t[what] == "ok" for t in proof) for what in proof[0]}, **({"wrong": wrong} if wrong else {}),
            "resource": written["resource"], "files": written["files"], "kilobytes": written["kilobytes"],
            "behind_it": "the inside of a building of the game has no walls: put an interior there with `map open`, or it looks empty"}


def house(at: tuple, out, *, name: str | None = None, edition: str = "legacy", keep_xml=None, force: bool = False) -> dict:
    """Takes a whole house away and closes the ground."""
    root = Path(out).resolve()
    with Work() as work:
        site = Site(at, work, LARGEST, up=120.0)
        h = _found(site)
        pack = Out(root, clean_name(name or root.name), edition, keep_xml, force)
        cutter = Cutter(work, pack)
        changed = lot.clear(cutter, pack, site, h)
        cutter.finish()
        written = pack.write()
        record = pack.record()
        record["cut"] = [{"at": list(h.middle), "heading": 0.0, "height": 3.0}]
        save_json(root / RECORD, record, indent=1)
        proof = lot.proof(site, h, root)
    wrong = [f"{what}: {text}" for what, text in proof.items() if text != "ok"]
    return {**_told(h), "changed": changed, "checked": {k: v == "ok" for k, v in proof.items()}, **({"wrong": wrong} if wrong else {}),
            "resource": written["resource"], "files": written["files"], "kilobytes": written["kilobytes"]}


def look_at_house(at: tuple) -> dict:
    with Work() as work:
        return _told(_found(Site(at, work, LARGEST, up=120.0)))


def _found(site: Site) -> House:
    """The house at a place, or the nearest one within eight metres."""
    x, y, z = site.at
    ground = earth(site, x, y, z)
    if ground is None:
        raise ForgeError(f"no ground to stand on at {x:g} {y:g} {z:g}", "stand beside the house in the game and copy your coordinates", next=f"fivemforge vanilla at {x:g} {y:g}")
    for reach in (1, 3, 5, 8):
        with contextlib.suppress(NoHouse):
            h = House(site, [carve.Frame(site.at, 0.0).block(-reach, reach, -reach, reach, 0, 3)], ground)
            break
    else:
        raise NoHouse("no house stands there, only things lower than a fence", "a point before the wall of the house",
                      next=f"fivemforge vanilla view {x:g} {y:g} {z:g} --out views")
    refuse_interior(site, h.blocks())
    return h


def _told(h: House) -> dict:
    return {"house": {"at": [round(c, 1) for c in h.middle], "size": list(h.size)}}


def in_file(path: Path, rows: list[dict], out, force: bool = False) -> dict:
    """Openings in one ydr, ydd or ybn, or in its XML, in the coordinates of the file."""
    out = Path(out)
    if out.exists() and not force:
        raise ForgeError(f"{out} exists already", "another name, or --force")
    if out.suffix.lower() != path.suffix.lower():
        raise ForgeError(f"{path.name} becomes a {path.suffix}, not {out.name}", f"--out <name>{path.suffix}")
    jobs = [Hole((r["at"][0], r["at"][1], r["at"][2] + r["sill"]), r["heading"] or 0.0, r["width"], r["height"], back=min(0.25, r["depth"]), depth=r["depth"]).job()
            for r in rows]
    with tempfile.TemporaryDirectory(prefix="forge-cut-") as td:
        tmp, binary = Path(td), path.suffix.lower() != ".xml"
        source = path
        if binary:
            source = tmp / f"{path.name}.xml"
            rage.to_xml(path, source)
        root = ET.parse(source).getroot()
        done = cutsolid.cut(root, jobs) if root.tag in ("BoundsFile", "Bounds") else cutmodel.cut(root, jobs)
        if not done:
            raise ForgeError("nothing stands in that opening", "the place counts in the model itself; `fivemforge asset check <file>` tells its box",
                             next=f"fivemforge asset check {path}")
        text = '<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(root, encoding="unicode")
        if not binary:
            write_text(out, text)
            return {"file": str(out), "cut": done}
        changed = tmp / f"{out.stem}{out.suffix}.xml"
        pictures = tmp / path.stem
        if pictures.is_dir() and path.stem != out.stem:
            pictures.rename(tmp / out.stem)
        write_text(changed, text)
        made = tmp / "out" / out.name
        rage.to_bin(changed, made, tex=tmp)
        out.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(made, out)
    return {"file": str(out), "cut": done, "not_done": "the other files of the building, e.g. its collision (.ybn, hi@....ybn): the same call for each", "next": f"fivemforge asset check {out}"}
