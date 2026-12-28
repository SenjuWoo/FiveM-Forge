---
title: Change an interior that exists
summary: Furniture, doors, light, entity sets, openings and new rooms in an MLO, also one from somebody else, without CodeWalker
group: maps
keywords: mlo edit, existing interior, foreign mlo, bought mlo, furniture, ytyp, move prop, remove prop, replace door, add room, cut wall, doorway, portal, sollumz, blender script, hi@, ma@, vanilla collision, seamless mlo, bound poly box, garage door
---
Two tools, both write a changed copy and compare it with the original. `map edit` changes what the ytyp and ymap say: objects, rooms, portals, sets, the place. `asset script` changes geometry: walls, floors, collision.

Tried on 47 interiors and about 900 ymaps of other authors: what was not asked for came out as it went in. Loading in the game was not tested.

Bought maps with asset escrow (a `.fxap` file) have locked models, but their ytyp, ymap and ybn stay open. So `map edit` works on them: objects, doors, light of a room, sets, portals, the place. `map view` draws their furniture as boxes and the walls from the collision. `asset script` cannot open a locked model: walls, textures and lamps inside a model stay as they are, only the author can change them. The locked files and the `.fxap` have to stay together, and the resource still runs only on servers whose key is entitled to it. Whether escrow accepts a changed ytyp in the game was not tested.

## Order of work

1. Work on a copy or commit first.
2. `fivemforge map info <resource> --picture plan.png --annotate` (add `--interior <name>` when a resource holds several MLOs, and `--refs <server>` to overlay script coordinates): rooms, portals, sets and `#N` object markers. `--room <name>` lists the objects of one room: number, model, place in the interior (`at`), place in the world (`world`).
3. `fivemforge map view <resource> --out before --annotate` (add `--interior <name>`, `--portal <id>`, `--object <id>` or `--camera x y z --look x y z`, one of them at a time; `--room` takes a number, a name or part of one). The camera may be given in the interior or in the world. Pictures the forge did not make are only replaced with `--force`.
4. Pick matching props visually with `fivemforge vanilla preview <model1> <model2> --out sheet.png` (shape, size, and a red arrow along `+Y`, where heading 0 points. Chairs, machines and doors of the game mostly face the other way, `-Y`: look at the picture).
5. Write `changes.json`, run `fivemforge map edit <resource> changes.json`. Without `--out` it only tells what would happen and reports `placement_warnings`: a changed object that now blocks a doorway, stands in another one or hangs in the air. What was like that before, and what hangs on a wall or ceiling, is not reported.
6. The same with `--out <copy>`. The answer lists findings that were not there before.
7. `fivemforge map view <copy> --out after --annotate`, compare, `fivemforge check <copy>`.
8. On the server: `ensure`, then reconnect. A restart alone does not show changed interiors.

## Objects and light

```json
{"changes": [
  {"do": "add", "model": "prop_table_03", "room": "lounge", "at": [2, 3], "heading": 45},
  {"do": "move", "object": 41, "by": [0, 0.5, 0]},
  {"do": "remove", "object": "prop_off_chair_01", "near": [4, 2, 0]},
  {"do": "replace", "object": "v_ret_chair", "every": true, "model": "v_corp_offchair"},
  {"do": "room", "room": "lounge", "timecycle": "int_extlight_large"},
  {"do": "set", "set": "christmas", "on": false, "objects": [{"model": "prop_xmas_tree_int", "room": "lounge", "at": [6, 4]}]}
]}
```

| Change | Fields |
|---|---|
| `add` | `model`, `at` or `world`, `heading` or `rot` [pitch, roll, yaw], `room`, `lod`, `tint`, `scale`, `dynamic`, `static`; `portal` hangs a door into an opening; `set` puts it into an entity set |
| `move` | `object`, then `at`, `world` or `by`, `heading` or `rot`, `to_room` |
| `remove`, `replace` | `object`; `replace` also `model`, `tint`, `lod` |
| `room` | `timecycle`, `secondary`, `blend`, `flags` |
| `portal` | `portal` (number), `flags`, `opacity`, `audio` |
| `set` | `set`, `on` (default state), `objects`, `drop` |
| `place` | `world`, `heading`: moves the whole interior |

- `object` is the number from `map info --room`, or a model name together with `room`, `near`, `portal`, `set` or `"every": true`.
- `at` with two numbers stands the object on the floor found in the collision. `world` takes the coordinates a player reads in the game.
- Several interiors in one resource: `"interior": "<name>"` beside `changes`. A plain ymap: `"map": "<name>"`, then `at` counts in the world.
- Numbers stay valid within one file of changes. After a removal list them again.
- Your own mesh: `fivemforge map prop couch.glb --out <resource of its own>`, start that resource first, then `add` the model.
- `h4_prop_h4_garage_door_01a` is an open dark frame, not a solid door: players see a frame and walk through it. Solid garage doors of the game: `prop_ss1_14_garage_door`, `m23_1_prop_m31_shutter_01a`, `prop_ch2_09c_garage_door`; `prop_bank_shutter` and `sf_prop_sf_shutter_01a` are perforated. Look first with `vanilla preview`.
- Another look of walls or furniture: `fivemforge texture set`, see `fivemforge guide textures`.

## A doorway in a wall

The wall exists up to three times: seen from inside, seen from outside, and in the collision. Name every file that has it.

```python
# cut.py: metres of the interior, as map info prints them
cut([4.5, 5.8, 0.0], [5.6, 6.2, 2.2])
```

```
fivemforge asset script stream/bar_shell.ydr stream/bar_ext.ydr stream/bar.ybn --run cut.py --out cut
```

Copy the results into `stream/`, then give the opening its portal. `between` is a box around the opening, its thinnest side is the wall:

```json
{"changes": [{"do": "opening", "from": "bar", "to": "outside", "between": [[4.5, 5.9, 0], [5.6, 6.1, 2.2]]}]}
```

Without a portal the room behind stays black. Between two rooms name both. A door follows with `add` and `portal`. If the game's own building stands around the interior, its wall is another one: see below and `fivemforge guide maps`.

## Inside a building of the game

The game's building has its own collision around the interior, and `map check` and `map view` cannot see it: the bay can look open and `map check` pass while a box of the vanilla `ybn` still blocks the doorway. Walk in with the game running before calling it done.

- `fivemforge vanilla building <x> <y>` lists the collision files that touch the building. They come in variants: `name.ybn` is the base (often one solid box over the whole building), `hi@name.ybn` is the high-detail collision (wall panels, jambs, thin boxes across the mouth of a bay) and `ma@name.ybn` the medium one. The base and `hi@` both load: stream a modified copy under the same file name for every variant over the opening. Editing only the base leaves the `hi@` panels in the doorway.
- `asset script` opens a `.ybn` of the game like any other file. Cut the opening in each variant, or delete the solid that blocks it.
- Collision of the game's buildings is often made of solid primitives (`Bound Poly Box`, `Bound Poly Capsule`), not triangle meshes. `cut` takes faces away from meshes; a solid primitive whose whole box lies inside the opening is removed too, one that crosses the opening is named in the answer (`... is a solid poly_box in the way and was not cut`) and you remove or reshape it in the script: `bpy.data.objects.remove(o)`, or move its vertices. `box` on a `.ybn` of solid primitives makes a new `Bound Poly Box` beside them instead of stretching one of theirs.

```python
# open the bay in the game's building: cut the base and the hi@ copy the same way
for name in ("dt1_15_0.ybn", "hi@dt1_15_0.ybn"):
    cut([-1.5, -0.3, 0.0], [1.5, 0.3, 2.6], only=[name])
```

## A new room

```python
look, solid = files["bar_shell.ydr"], files["bar.ybn"]
cut([4.5, 5.8, 0.0], [5.6, 6.2, 2.2])
rows = [("wood_floor", [4, 6.0, -0.1], [7, 9, 0]), ("plaster", [3.9, 6.1, 0], [4, 9, 2.8]), ("plaster", [7, 6.1, 0], [7.1, 9, 2.8]),
        ("plaster", [3.9, 9, 0], [7.1, 9.1, 2.8]), ("plaster", [3.9, 6.1, 2.8], [7.1, 9.1, 2.9])]
for texture, lo, hi in rows:
    box(look, lo, hi, texture)       # a material by part of its or its texture's name
    box(solid, lo, hi, 0, room=6)    # collision; 6 is the number the new room will get
```

```json
{"changes": [
  {"do": "fit", "model": "bar_shell"},
  {"do": "new_room", "name": "bar_annex", "between": [[4, 6, 0], [7, 9, 2.8]]},
  {"do": "opening", "from": "bar_bar", "to": "bar_annex", "between": [[4.5, 5.9, 0], [5.6, 6.1, 2.2]]},
  {"do": "add", "model": "prop_table_03", "room": "bar_annex", "at": [5.5, 8]}
]}
```

- The new room gets the next free number: rooms in `map info` plus one, limbo is 0. The floor carries that number, or everything vanishes while standing in it.
- `fit` tells the ytyp the new size of a model that grew.
- `fivemforge map check` finds a missing floor, a hole in the doorway and a wrong portal.
- For larger additions build an interior of its own with `fivemforge map mlo` and let the two meet at a doorway to the outside.

## More with the script

It is Blender Python with Sollumz. `files` holds the opened files by name, `meshes(top)` their meshes, `say(text)` answers. A model that the interior places once stands in its place, others keep their own origin. Lights of a ydr are objects there too. The answer compares materials, textures, lights, bones and levels before and after; triangles without area and doubles are dropped by the export.

```python
for o in files["bar_shell.ydr"].children_recursive:
    if o.type == "LIGHT":
        o.data.energy *= 0.6
        say(o.name)
```

## What stays behind

- Coordinates in scripts: door locks, targets, stashes, shops, spawn points. Search the server for the old numbers.
- Sound occlusion (`<number>.ymt`) belongs to the exact place and the exact portals. After `place` or `opening` it no longer fits: `fivemforge guide mlo`.
- Collision that the author baked in for furniture: a removed table may still be solid. `cut` in the `.ybn` alone takes it away.
- Files in `stream_enhanced/`: `map edit` changes identical twins too and names the others. After `asset script` convert again: `fivemforge asset convert <resource> --to enhanced`.
