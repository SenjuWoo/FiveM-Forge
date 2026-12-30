"""map mlo --from: a house somebody modelled becomes an interior people walk through.

    plan(file)                      # which rooms and openings were found, what is unsure; writes nothing but the picture
    describe(file, folder, name)    # the same as a description for `map mlo`, with one mesh for each room beside it

blender/rooms.py finds the rooms. The result is an ordinary description: a door can be hung, a room gets a kind and is furnished, by changing
a word in it.
"""
from __future__ import annotations

import json
from pathlib import Path

from .. import blend
from ..util import ForgeError, write_text
from . import props, surfaces

# words in the names of materials, first hit wins; what fits no word sounds and marks like plaster
SOUNDS = (("glass glas vidrio window_pane", "glass"), ("brick ziegel ladrillo backstein", "brick"), ("carpet teppich rug alfombra", "carpet"),
          ("parquet plank laminate floorboard dielen", "wood_floor"), ("wood holz madera oak pine eiche timber", "wood"),
          ("tile fliese ceramic azulejo porcelain", "tile"), ("marble granite stone stein marmor", "marble"), ("concrete beton cement hormigon", "concrete"),
          ("corrugated trapez", "sheet_metal"), ("metal steel iron stahl chrome alu brass", "metal"), ("leather leder cuero", "leather"),
          ("fabric cloth stoff curtain tela", "fabric"), ("asphalt tar roof dach", "asphalt"), ("plaster wall paint putz ceiling wand drywall", "plaster"))
ROOMS_TRIANGLES = 60000


def sound(material: str) -> tuple[str, bool]:
    """(collision of the game, was it known by its name)"""
    word = material.lower()
    for words, recipe in SOUNDS:
        if any(w in word for w in words.split()):
            return surfaces.RECIPES[recipe].collision, True
    return surfaces.RECIPES["plaster"].collision, False


def _look(file, scale: float, folder=None, picture=None) -> dict:
    file = Path(file)
    if not file.is_file():
        raise ForgeError(f"no file {file}", "the model of the house: " + ", ".join(props.FORMATS))
    if file.suffix.lower() not in props.FORMATS:
        raise ForgeError(f"{file.name}: {file.suffix or 'no extension'} is not a mesh this reads", "export it as " + ", ".join(props.FORMATS))
    if not 0.0001 <= scale <= 1000:
        raise ForgeError(f"--scale {scale:g} is no size", "1 leaves it, 0.01 for a file in centimetres")
    r = blend.run("rooms.py", {"file": str(file.resolve()), "scale": scale, "folder": str(folder) if folder else None,
                               "picture": str(Path(picture).resolve()) if picture else None})
    if r.get("error"):
        raise ForgeError(f"{file.name} has no mesh to look at", "objects in it: " + (", ".join(r["objects"]) or "none"))
    return r


def _said(r: dict, file, scale: float) -> dict:
    unknown = [m for m in r["materials"] if not sound(m)[1]]
    unsure = list(r["unsure"])
    if max(r["size"]) > 150:
        unsure.append(f"{max(r['size']):.0f} m across: a file in centimetres needs --scale 0.01")
    elif max(r["size"]) < 2.5:
        unsure.append(f"only {max(r['size']):.2f} m across: a file in other units needs --scale, for example 100 or 0.0254 for inches")
    reached = {n for o in r["openings"] for n in (o["from"], o["to"])} | {n for s in r["stairs"] for n in (s["low"], s["high"])}
    unsure += [f"{x['name']} has no opening: nobody gets in. Is its door closed in the model? Name the leaf door_1 and it is left out" for x in r["rooms"] if x["name"] not in reached]
    if r["rooms"] and "outside" not in reached:
        unsure.append("no opening leads outside")
    unsure += [f"the opening from {o['from']} to {o['to']} is {o['width']:.1f} m wide: one large room, or two?" for o in r["openings"] if o["width"] > 5]
    if unknown:
        unsure.append("steps and bullets sound like plaster on: " + ", ".join(m or "faces without material" for m in unknown[:8]) + ". A name with wood, tile, metal ... in it says more")
    ways = [f"{o['from']} to {o['to']}: {'window' if o['sill'] >= 0.3 else 'door' if o.get('door') else 'doorway'} {o['width']:g} x {o['height']:g} m" for o in r["openings"]]
    return {"model": Path(file).name, "size": r["size"], "triangles": r["triangles"], "found_by": "names" if r["named"] else "looking for closed walls",
            "rooms": [{"name": x["name"], "area_m2": x["area"], "height": x["height"], "floor_z": round(x["z"], 2)} for x in r["rooms"]],
            "openings": ways, "stairs": [f"{s['low']} up to {s['high']}" for s in r["stairs"]], "unsure": unsure}


NO_ROOMS = ("walls have to stand around it, closed below the ceiling, with a floor. Or say it yourself: a box named room_kitchen for every room and a "
            "plane named portal_kitchen_outside in every doorway, then the names are taken")


def plan(file, scale: float = 1.0, picture=None) -> dict:
    r = _look(file, scale, None, picture)
    if not r["rooms"]:
        raise ForgeError(f"{Path(file).name}: no room was found in {r['size'][0]:g} x {r['size'][1]:g} x {r['size'][2]:g} m",
                         "; ".join([NO_ROOMS, *_said(r, file, scale)["unsure"][:2]]), next="fivemforge guide mlo-from-model")
    return _said(r, file, scale)


def describe(file, folder, name: str, scale: float = 1.0) -> tuple[dict, dict]:
    """(description, what was found); the meshes go to <folder>/model."""
    folder = Path(folder)
    r = _look(file, scale, folder / "model")
    if not r["rooms"]:
        plan(file, scale)   # says why
    rooms = {}
    for x in r["rooms"]:
        if not x["triangles"]:
            continue
        write_text(folder / "model" / f"{x['name']}.json", json.dumps({"solids": r["solids"].get(x["name"], {})}, separators=(",", ":")))
        rooms[x["name"]] = {"mesh": f"model/{x['name']}.glb", "origin": x["origin"], "outline": x["outline"], "z": round(x["z"], 3), "height": max(x["height"], 2.0)}
    openings = [{"type": "window" if o["sill"] >= 0.3 else "door" if o.get("door") else "arch", "from": o["from"], "to": o["to"], "at": o["at"],
                 "direction": o["direction"], "width": o["width"], "height": o["height"], **({"sill": o["sill"]} if o["sill"] else {})}
                for o in r["openings"] if o["from"] in rooms and o["to"] in (*rooms, "outside")]
    spec = {"name": name, "wall": 0.06, "rooms": rooms, "openings": openings,
            "stairs": [{"from": s["low"], "to": s["high"], "hole": s["outline"]} for s in r["stairs"]],
            "outside": {"mesh": "model/outside.glb"} if r.get("outside") else False}
    return spec, _said(r, file, scale)
