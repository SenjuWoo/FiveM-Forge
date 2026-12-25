"""map view: what a resource looks like, rendered from its binary files. Props of the game come out of the installed one; without it they are
blue boxes of their size."""
from __future__ import annotations

import shutil
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from .. import blend, place, rage, vanilla
from ..util import ForgeError
from . import check, geo, meta, models

LIMIT = 4000  # entities of one picture
REAL = 150  # different props of the game in one picture; more of them stay boxes


def interiors(found: dict) -> list[dict]:
    names = check.texts(found)
    return [a for f in found.get("ytyp", {}).values() for a in meta.load(f, names)["archetypes"] if a["_type"] == "CMloArchetypeDef"]


def from_game(names: list[str]) -> tuple[dict[str, Path], list[Path]]:
    """Files of the installed game for these models, and the texture dictionaries they use."""
    if not vanilla.ready():
        return {}, []
    files, books = {}, set()
    for n in names[:REAL]:
        known = vanilla.archetype(meta.name_hash(n)) or {"name": n, "txd": ""}  # a ymap may hold only the hash
        hit = vanilla.file(known["name"], "ydr") or vanilla.file(known["name"], "yft")
        if hit:
            files[n] = hit["at"]
            book = vanilla.file(known["txd"] or "", "ytd")
            books |= {book["at"]} if book else set()
    got = place.fetch([*files.values(), *sorted(books)])
    return {n: got[at] for n, at in files.items() if at in got}, [got[at] for at in sorted(books) if at in got]


def storeys(rooms: list[dict]) -> list[tuple]:
    """(name, floor, height of the cut) for a picture of each level without the ceilings over it."""
    out: list[tuple] = []
    for r in sorted(rooms, key=lambda r: r["bbMin"][2]):
        floor, top = r["bbMin"][2], r["bbMax"][2]
        if not out or floor - out[-1][1] > 1.5:
            out.append((f"level_{len(out)}", floor, floor + min(2.3, max(top - floor - 0.15, 0.5))))
    return out[:6]


def render(path, out, *, room: str | None = None, sets: tuple = (), size: int = 960) -> dict:
    found = check.files(path)
    drawables = {meta.name_hash(n): (n, f) for n, f in found.get("ydr", {}).items()}
    names = {h: n for h, (n, _) in drawables.items()}
    entities, rooms, levels, note = [], [], [], None
    made = interiors(found)
    if made:
        mlo = made[0]
        if len(made) > 1:
            note = f"{len(made)} interiors in there, this is {mlo['name']}"
        entities = [(e, True) for e in mlo["entities"]]
        have = {meta.name_hash(s["name"]): s["name"] for s in mlo["entitySets"]}
        shown = {meta.name_hash(s) for s in sets if s != "all"}
        if shown - set(have):
            raise ForgeError(f"no entity set {', '.join(s for s in sets if s != 'all' and meta.name_hash(s) not in have)}",
                             "sets: " + (", ".join(have.values()) or "this interior has none"))
        for s in mlo["entitySets"]:
            if meta.name_hash(s["name"]) in shown or "all" in sets:
                entities += [(e, True) for e in s["entities"]]
        rooms = [(r["name"], r["bbMin"], r["bbMax"]) for r in mlo["rooms"][1:] if not room or room in r["name"]]
        if room and not rooms:
            raise ForgeError(f"no room {room!r}", "rooms: " + ", ".join(r["name"] for r in mlo["rooms"][1:]))
        if not room:
            levels = storeys(mlo["rooms"][1:])
        base, turn = (0.0, 0.0, 0.0), geo.IDENTITY
    outer = []
    for f in found.get("ymap", {}).values():
        m = meta.load(f, names)
        for e in m["entities"]:
            if e["_type"] == "CMloInstanceDef":
                base, turn = e["position"], e["rotation"]
            else:
                outer.append(e)
    placed = [(e["archetypeName"], e["position"], geo.world(e["rotation"])) for e, _ in entities]
    if made:  # the building around it, seen in the space of the interior
        back = geo.conj(turn)
        placed += [(e["archetypeName"], geo.rotate(back, geo.sub(e["position"], base)), geo.mul(back, geo.world(e["rotation"])))
                   for e in outer] if not room else []
    else:
        placed = [(e["archetypeName"], e["position"], geo.world(e["rotation"])) for e in outer]
        if placed:
            mid = geo.scale(geo.add(*geo.bounds(p for _, p, _ in placed)), 0.5)
            placed = [(n, geo.sub(p, mid), q) for n, p, q in placed]
    if not placed:  # single models side by side
        x = 0.0
        for n, f in list(found.get("ydr", {}).items())[:20]:
            placed.append((n, (x, 0.0, 0.0), geo.IDENTITY))
            x += 3.0
    if not placed:
        raise ForgeError(f"nothing to draw in {path}", "a ymap, a ytyp with an interior, or ydr files")
    skipped = max(0, len(placed) - LIMIT)
    placed, wanted, unknown = placed[:LIMIT], {}, set()
    with tempfile.TemporaryDirectory(prefix="forge-view-") as td:
        tmp, jobs = Path(td), []
        for n in {n for n, _, _ in placed}:
            h = meta.name_hash(n)
            if h in drawables:
                wanted[drawables[h][0]] = None
                jobs.append(drawables[h])
            elif known := models.find(n):
                wanted[n] = [known["lo"], known["hi"]]
            else:
                unknown.add(n)
        boxes = sorted(n for n, box in wanted.items() if box)
        game, books = from_game(boxes)
        boxes = [n for n in boxes if n not in game]
        wanted.update(dict.fromkeys(game))
        jobs += game.items()
        textures = tmp / "textures"
        textures.mkdir()

        def export(job):
            name, f = job
            dest = tmp / f"{name}.{'yft' if '.yft' in f.name else 'ydr'}.xml"
            if f.suffix == ".xml":
                shutil.copyfile(f, dest)
            else:
                rage.to_xml(f, dest)
        with ThreadPoolExecutor(4) as pool:
            list(pool.map(export, jobs))
            list(pool.map(lambda f: rage.to_xml(f, textures / f"{f.stem}.ytd.xml"), [f for f in found.get("ytd", {}).values() if f.suffix != ".xml"]))
            list(pool.map(lambda f: rage.to_xml(f, tmp / "game" / f"{f.stem}.ytd.xml"), books))
        for d in sorted(tmp.rglob("*.dds"), key=lambda d: "game" in d.parts or d.parent.name in game):  # a texture of the resource wins
            if textures not in d.parents and not (textures / d.name).exists():
                shutil.copyfile(d, textures / d.name)
        out = Path(out).resolve()
        out.mkdir(parents=True, exist_ok=True)
        r = blend.run("map_render.py", {
            "folder": str(tmp), "textures": str(textures), "models": wanted, "rooms": rooms, "levels": levels, "around": bool(room),
            "outside": not room and bool(outer or not made), "out": str(out), "width": size,
            "height": round(size * 0.62),
            "entities": [(drawables[h][0] if (h := meta.name_hash(n)) in drawables else n, p, q) for n, p, q in placed if n not in unknown]})
    r.pop("blender_warnings", None)
    r["drawn"] = len(placed)
    if skipped:
        r["not_drawn"] = skipped
    if unknown:
        r["unknown_models"] = sorted(unknown)[:20]
    if boxes:
        r["drawn_as_boxes"] = boxes[:20]
    if note:
        r["note"] = note
    return r
