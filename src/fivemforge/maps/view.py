"""map view: what a resource looks like, rendered from its binary files. Props of the game come out of the installed one; without it they are
blue boxes of their size."""
from __future__ import annotations

import re
import shutil
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from .. import blend, pictures, place, rage, vanilla
from ..util import ForgeError
from . import bounds, check, geo, meta, models
from .plan import pick_interior

SOLID = "collision of the interior"
LIMIT = 4000  # entities of one picture
FURNITURE = 4.0  # metres: encrypted models up to here become a box, larger ones are walls and would hide the room
AROUND = 60.0  # metres: what stands further from an interior is left out, else the building is a dot in the picture
REAL = 150  # different props of the game in one picture; more of them stay boxes


def _drawn(out: Path, job: dict) -> dict:
    """Blender's answer. It can die in the graphics driver when the card is busy or the interior large: then it goes on with the pictures
    that are missing, as long as every start brings new ones."""
    was = {p: p.stat().st_mtime_ns for p in out.glob("*.png")}
    have, tries = [], 0
    while True:
        try:
            return blend.run("map_render.py", {**job, "have": have})
        except ForgeError as e:
            fresh = sorted((p for p in out.glob("*.png") if was.get(p) != p.stat().st_mtime_ns), key=lambda p: p.stat().st_mtime_ns)
            done = [p.stem for p in fresh[:-1]]   # the newest may be half a picture
            tries = tries + 1 if len(done) <= len(have) else 0
            if "without a result" not in str(e) or tries > 1:
                for half in fresh:
                    half.unlink(missing_ok=True)
                raise
            have = done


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


def stand_ins(found: dict, locked: dict[str, Path], made: list) -> tuple[dict, list[str]]:
    """Encrypted models: a box of the size in the ytyp for furniture, the open collision of the interior for its walls."""
    sizes = {}
    for f in found.get("ytyp", {}).values():
        for a in meta.load(f)["archetypes"]:
            sizes[meta.name_hash(a["name"])] = [list(a["bbMin"]), list(a["bbMax"])]
    out, walls = {}, []
    for n in locked:
        box = sizes.get(meta.name_hash(n))
        if box and max(b - a for a, b in zip(*box)) <= FURNITURE:
            out[n] = box
        else:
            walls.append(n)
    if walls and made:
        for n, f in found.get("ybn", {}).items():
            if meta.name_hash(n) == meta.name_hash(made[0]["name"]) and not check.escrowed(f):
                points, faces = [], []
                for p in bounds.load(f)["parts"]:
                    faces += [[len(points) + i for i in t[:3]] for t in p.triangles]
                    points += [list(v) for v in p.vertices]
                out[SOLID] = {"points": points, "faces": faces}
    return out, walls


def _targeted_cameras(mlo: dict | None, *, camera=None, look=None, portal: int | None = None, object_id: int | None = None) -> list[dict]:
    """Build custom viewpoint specs for --camera/--look, --portal or --object."""
    if camera is not None:
        eye = list(camera)
        target = list(look) if look is not None else [eye[0], eye[1] + 5.0, eye[2]]
        return [{"name": "camera", "eye": eye, "target": target, "fov": 72, "sky": 0.45, "exposure": 0.5}]
    if portal is not None:
        if not mlo or not (0 <= portal < len(mlo["portals"])):
            raise ForgeError(f"no portal {portal}", "check portal indices with `map info <resource> --full`")
        corners = [q[:3] for q in mlo["portals"][portal]["corners"]]
        if len(corners) != 4:
            raise ForgeError(f"portal {portal} does not have 4 corners", "choose another portal")
        mid = geo.scale(geo.add(geo.add(corners[0], corners[1]), geo.add(corners[2], corners[3])), 0.25)
        u = geo.sub(corners[1], corners[0])
        v = geo.sub(corners[2], corners[1])
        n = geo.unit(geo.cross(u, v))
        if geo.length(n) < 0.1:
            n = (0.0, 1.0, 0.0)
        return [  # "free": the renderer comes closer when a wall stands between
            {"name": f"portal_{portal}_{side}", "eye": list(geo.add(mid, geo.scale(n, 2.5 * k))), "free": True, "target": list(mid), "fov": 78,
             "sky": 0.4, "exposure": 0.55} for side, k in (("a", 1), ("b", -1))]
    if object_id is not None:
        if not mlo or not (0 <= object_id < len(mlo["entities"])):
            raise ForgeError(f"no object {object_id}", "check object indices with `map info <resource> --room <name>`")
        pos = mlo["entities"][object_id]["position"]  # from where it is seen best, only the renderer can tell
        return [{"name": f"object_{object_id}", "target": [pos[0], pos[1], pos[2] + 0.5], "fov": 60, "sky": 0.45, "exposure": 0.55}]
    return []


def _gap(p, lo, hi) -> float:
    """Metres from a point to a box, 0 inside."""
    return geo.length(tuple(max(lo[i] - p[i], 0.0, p[i] - hi[i]) for i in range(3)))


def own_space(eye, look, lo, hi, base, turn) -> tuple[tuple, tuple | None, str]:
    """--camera and --look may be the interior's own (`at` of map info) or of the map (`world`, what scripts use): whichever is at the building."""
    back = geo.conj(turn)
    moved = [geo.rotate(back, geo.sub(p, base)) if p is not None else None for p in (eye, look)]
    near, far = _gap(eye, lo, hi), _gap(moved[0], lo, hi)
    if min(near, far) > AROUND:
        raise ForgeError(f"the camera stands {min(near, far):.0f} m from the interior", "take `at` or `world` of an object: map info <resource> --room <name>")
    return (tuple(eye), look, "interior") if near <= far else (moved[0], moved[1], "map")


def through(placed: list, own: int, sizes: dict, lo, hi) -> list[int]:
    """Stand-in boxes of large objects outside (index from `own` on) that reach into the interior: a solid block would hide the rooms."""
    out = []
    for i, (n, p, q, *size) in enumerate(placed[own:], own):
        box = sizes.get(n)
        if isinstance(box, list) and max(b - a for a, b in zip(*box)) > FURNITURE:
            a, b = geo.world_box(*box, p, q, *size)
            if all(a[k] < hi[k] and b[k] > lo[k] for k in range(3)):
                out.append(i)
    return out


def around(eye, placed: list, sizes: dict) -> list[int]:
    """Which placed objects are stand-in boxes with the camera inside: they would fill the whole picture."""
    out = []
    for i, (n, p, q, *size) in enumerate(placed):
        box, (flat, up) = sizes.get(n), size or (1.0, 1.0)
        if isinstance(box, list) and _gap(geo.rotate(geo.conj(q), geo.sub(eye, p)), *([c[0] * flat, c[1] * flat, c[2] * up] for c in box)) < 0.05:
            out.append(i)
    return out


def standing(maps: dict, mlo: dict, near=None) -> tuple[dict | None, int]:
    """(the entity that places this interior, how many do). With several, the one next to a camera given in the world."""
    h = meta.name_hash(mlo["name"])
    rows = [e for m in maps.values() for e in m["entities"] if e["_type"] == "CMloInstanceDef" and meta.name_hash(e["archetypeName"]) == h]
    return (min(rows, key=lambda e: geo.length(geo.sub(e["position"], near))) if near is not None and rows else rows[0] if rows else None), len(rows)


def pick_rooms(mlo: dict, room: str) -> list[dict]:
    """Rooms by number, name or part of a name."""
    every, low = mlo["rooms"][1:], str(room).lower()
    hits = [r for i, r in enumerate(every, 1) if low in (str(i), r["name"].lower())] or [r for r in every if low in r["name"].lower()]
    if not hits:
        raise ForgeError(f"no room {room!r}", "rooms: " + ", ".join(r["name"] for r in every))
    return hits


def _file_name(name: str) -> str:
    return re.sub(r"[^\w.-]+", "_", name)


def render(path, out, *, room: str | None = None, sets: tuple = (), size: int = 960,
           interior: str | None = None, annotate: bool = False, camera=None, look=None,
           portal: int | None = None, object_id: int | None = None, force: bool = False) -> dict:
    if look is not None and camera is None:
        raise ForgeError("--look without --camera", "--camera <x> <y> <z> says where to stand, --look at what")
    if sum(x is not None for x in (camera, portal, object_id)) > 1:
        raise ForgeError("one of --camera, --portal and --object at a time", "each picks its own point of view")
    found, frame = check.files(path), None
    drawables = {meta.name_hash(n): (n, f) for n, f in found.get("ydr", {}).items()}
    names = {h: n for h, (n, _) in drawables.items()}
    entities, rooms, levels, note = [], [], [], None
    labels: list[tuple] = []
    made = interiors(found)
    mlo = None
    if made:
        mlo = pick_interior(made, interior)
        if len(made) > 1 and not interior:
            note = f"{len(made)} interiors in there, this is {mlo['name']}; use --interior <name> for another"
        entities = [(e, True, i) for i, e in enumerate(mlo["entities"])]
        have = {meta.name_hash(s["name"]): s["name"] for s in mlo["entitySets"]}
        shown = {meta.name_hash(s) for s in sets if s != "all"}
        if shown - set(have):
            raise ForgeError(f"no entity set {', '.join(s for s in sets if s != 'all' and meta.name_hash(s) not in have)}",
                             "sets: " + (", ".join(have.values()) or "this interior has none"))
        for s in mlo["entitySets"]:
            if meta.name_hash(s["name"]) in shown or "all" in sets:
                entities += [(e, True, None) for e in s["entities"]]
        if annotate:
            for idx, e in enumerate(mlo["entities"]):
                labels.append((f"#{idx}", e["position"]))
        rooms = [(_file_name(r["name"]), r["bbMin"], r["bbMax"]) for r in (pick_rooms(mlo, room) if room else mlo["rooms"][1:])]
        if not room:
            levels = storeys(mlo["rooms"][1:])
        base, turn = (0.0, 0.0, 0.0), geo.IDENTITY
    elif room or portal is not None or object_id is not None:
        raise ForgeError(f"no interior in {path}", "--room, --portal and --object are for interiors (.ytyp); --camera works on maps too")
    far, space, mid = 0, None, (0.0, 0.0, 0.0)
    maps = {n: meta.load(f, names) for n, f in found.get("ymap", {}).items()}
    outer = [e for m in maps.values() for e in m["entities"] if e["_type"] != "CMloInstanceDef"]

    def grown(e):
        return e["scaleXY"], e["scaleZ"]
    if made:
        here, copies = standing(maps, mlo, camera)
        if here:
            base, turn = here["position"], here["rotation"]
        if copies > 1:
            note = (note + ". " if note else "") + f"{mlo['name']} stands at {copies} places, this is the one at {[round(c, 1) for c in base]}"
    placed = [(e["archetypeName"], e["position"], geo.world(e["rotation"]), *grown(e)) for e, _, _ in entities]
    if made:  # the building around it, seen in the space of the interior
        back = geo.conj(turn)
        lo, hi = geo.bounds(p for r in mlo["rooms"][1:] or mlo["rooms"] for p in (r["bbMin"], r["bbMax"]))
        frame = [[v - 1 for v in lo], [v + 1 for v in hi]]
        for e in outer if not room else ():
            at = geo.rotate(back, geo.sub(e["position"], base))
            if any(at[i] < lo[i] - AROUND or at[i] > hi[i] + AROUND for i in (0, 1)):
                far += 1
            else:
                placed.append((e["archetypeName"], at, geo.mul(back, geo.world(e["rotation"])), *grown(e)))
    else:
        placed = [(e["archetypeName"], e["position"], geo.world(e["rotation"]), *grown(e)) for e in outer]
        if placed:
            mid = geo.scale(geo.add(*geo.bounds(p for _, p, *_ in placed)), 0.5)
            placed = [(n, geo.sub(p, mid), *more) for n, p, *more in placed]
    if not placed:  # single models side by side
        x = 0.0
        for n, f in list(found.get("ydr", {}).items())[:20]:
            placed.append((n, (x, 0.0, 0.0), geo.IDENTITY, 1.0, 1.0))
            x += 3.0
    if not placed:
        raise ForgeError(f"nothing to draw in {path}", "a ymap, a ytyp with an interior, or ydr files")
    if camera is not None:
        if made:
            camera, look, space = own_space(camera, look, lo, hi, base, turn)
        else:  # a map is drawn around its middle
            camera, look, space = geo.sub(camera, mid), geo.sub(look, mid) if look is not None else None, "map"
    cameras = _targeted_cameras(mlo, camera=camera, look=look, portal=portal, object_id=object_id)
    if cameras:
        rooms, levels = [], []
    outside = not room and not cameras and bool(outer or not made or not rooms)
    out = pictures.folder(out, [*(c["name"] for c in cameras), *(r[0] for r in rooms), *(v[0] for v in levels),
                                *(("outside_south_west", "outside_north_east", "top") if outside else ())], force)
    skipped = max(0, len(placed) - LIMIT)
    placed, wanted, unknown, locked = placed[:LIMIT], {}, set(), {}
    with tempfile.TemporaryDirectory(prefix="forge-view-") as td:
        tmp, jobs = Path(td), []
        for n in {n for n, *_ in placed}:
            h = meta.name_hash(n)
            if h in drawables and check.escrowed(drawables[h][1]):
                locked[drawables[h][0]] = drawables[h][1]
            elif h in drawables:
                wanted[drawables[h][0]] = None
                jobs.append(drawables[h])
            elif known := models.find(n):
                wanted[n] = [known["lo"], known["hi"]]
            else:
                unknown.add(n)
        if locked and not wanted and not made:
            raise ForgeError(f"{path}: every model is encrypted (FXAP)", "only its author can open it")
        # only REAL kinds of props are fetched: the ones of the interior first, and of those the ones next to what the picture shows
        goal = cameras[0]["target"] if cameras else geo.scale(geo.add(*geo.bounds(p for b in rooms for p in b[1:])), 0.5) if rooms else (0.0, 0.0, 0.0)
        rank: dict[str, tuple] = {}
        for i, (n, p, *_) in enumerate(placed):
            here = (i >= len(entities), geo.length(geo.sub(p, goal)))
            rank[n] = min(rank.get(n, here), here)
        boxes = sorted((n for n, box in wanted.items() if box), key=lambda n: (rank[n], n))
        over = max(0, len(boxes) - REAL)
        game, books = from_game(boxes)
        boxes = [n for n in boxes if n not in game]
        wanted.update(dict.fromkeys(game))
        instead, walls = stand_ins(found, locked, made) if locked else ({}, [])
        wanted.update(instead)
        if SOLID in instead:
            placed.append((SOLID, (0.0, 0.0, 0.0), geo.IDENTITY, 1.0, 1.0))
        inside = {i for c in cameras if "eye" in c for i in around(c["eye"], placed, wanted)}
        blocks = through(placed, len(entities), wanted, lo, hi) if made else []
        placed = [e for i, e in enumerate(placed) if i not in inside and i not in blocks and e[0] not in unknown]
        number = {id(p): i for i, (_, p, *_) in enumerate(placed)}  # the places are the very objects of the interior
        if object_id is not None:
            e = mlo["entities"][object_id]
            if id(e["position"]) not in number:
                raise ForgeError(f"object {object_id} ({e['archetypeName']}) cannot be drawn: its model is not here",
                                 "fivemforge vanilla index brings the models of the game" if not vanilla.ready() else "the resource does not hold it")
            cameras[0] |= {"object": number[id(e["position"])],
                           "room": next(([list(r["bbMin"]), list(r["bbMax"])] for r in mlo["rooms"][1:] if object_id in r["attachedObjects"]), None)}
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
            list(pool.map(lambda f: rage.to_xml(f, textures / f"{f.stem}.ytd.xml"), [f for f in found.get("ytd", {}).values() if f.suffix != ".xml" and not check.escrowed(f)]))
            list(pool.map(lambda f: rage.to_xml(f, tmp / "game" / f"{f.stem}.ytd.xml"), books))
            if vanilla.ready():
                list(pool.map(lambda f: rage.to_xml(f, tmp / "game" / f"{f.stem}.ytd.xml"), place.more_books(tmp, tmp)))
        for d in sorted(tmp.rglob("*.dds"), key=lambda d: "game" in d.parts or d.parent.name in game):  # a texture of the resource wins
            if textures not in d.parents and not (textures / d.name).exists():
                shutil.copyfile(d, textures / d.name)
        r = _drawn(out, {
            "folder": str(tmp), "textures": str(textures), "models": wanted, "rooms": rooms, "levels": levels, "frame": frame, "around": bool(room),
            "outside": outside, "out": str(out), "width": size,
            "height": round(size * 0.62), "cameras": cameras, "annotate": bool(annotate),
            "labels": [{"id": tag, "entity": number[id(p)]} for tag, p in labels if id(p) in number],
            "entities": [(drawables[h][0] if (h := meta.name_hash(n)) in drawables else n, p, q, s) for n, p, q, *s in placed]})
    for shot in r["pictures"]:
        pictures.sign(shot["file"])
    if not r["pictures"]:
        r |= {"ok": False, "error": "no picture: no room has a place to stand", "fix": "--camera <x> <y> <z> --look <x> <y> <z>"}
    if annotate and not made:
        r["not_annotated"] = "a ymap has no object numbers for map edit"
    r.pop("blender_warnings", None)
    if hidden := r.pop("hidden", None):
        r["warning"] = f"no clear view of {', '.join(hidden)}: something stands around it. Try --camera, or --room <name>"
    r["drawn"] = len(placed)
    if skipped:
        r["not_drawn"] = skipped
    if unknown:
        r["unknown_models"] = sorted(unknown)[:20]
    if space:
        r["camera_given_in"] = f"coordinates of the {space}"
    if inside:
        r["taken_away"] = f"{len(inside)} stand-in boxes with the camera inside"
    if blocks:
        r["left_out_inside"] = f"{len(blocks)} large objects of the outside that reach into the interior, for lack of their model"
    if boxes:
        r["drawn_as_boxes"] = sorted(boxes)[:20]
        if len(boxes) > 20:
            r["boxes"] = f"{len(boxes)} kinds" + (f"; at most {REAL} kinds of props are fetched, {over} more were left, the farthest" if over and vanilla.ready() else "")
    if r.get("blank"):
        r["warning"] = f"one colour only, nothing to see: {', '.join(r['blank'])}. Move --camera, or try --object <id> or --room <name>"
    if far:
        r["left_out"] = f"{far} objects more than {AROUND:.0f} m from the interior"
    if locked:
        r["encrypted"] = {"models": len(locked), "furniture": "drawn as boxes of its size",
                          "walls": "drawn from the collision, without textures" if SOLID in instead else f"not drawn: {', '.join(sorted(walls)[:12]) or 'none'}"}
    if note:
        r["note"] = note
    return r
