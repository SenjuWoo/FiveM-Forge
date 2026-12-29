---
title: Maps: which kind, placing props, removing props
summary: ymap, MLO, IPL or entity set; props placed from Menyoo, coordinates or a spec; taking away game props; several maps on one server
group: maps
keywords: ymap, menyoo, map editor, place props, custom map, remove prop, delete prop, ipl, car generator, lod, conflict, map not loading, hei, streaming, codewalker
---
Files were built with the forge, read back and compared with the game's own. Nothing here was watched in a running game.

## Which kind of map

| You want | Take | Command |
|---|---|---|
| Props, lamps, parked cars outdoors | a placement map (ymap) | `fivemforge map build` |
| Props that a script gives, moves or takes away | no map: the server creates the objects | `fivemforge new prop`, `fivemforge guide props` |
| A building of the game to walk into from the street | an opening and an interior behind it | `fivemforge map open`, `fivemforge guide mlo-open` |
| A room to walk into, with its own light and doors | an interior (MLO) | `fivemforge map mlo`, `fivemforge guide mlo`; `fivemforge map place` puts it into the city |
| An interior the game already has | nothing to build: switch it on | `fivemforge data interiors <words>`, `fivemforge guide interiors` |
| Variants of one interior (stock, damage, christmas) | entity sets inside the MLO | `entity_sets` in the spec |
| A part of the world that is there or not | an IPL: a ymap with flag 1 (scripted), `RequestIpl` and `RemoveIpl` on each client | for the game's own IPLs |
| Another look of a game building's inside | edit that ymap or ytyp in CodeWalker | then `fivemforge map check` |

A shell of walls placed as a prop is no interior: rain falls in, daylight and street sound go through the walls. Use an MLO as soon as there is a roof and a door.

## Order of work

1. `fivemforge survey <server>` for maps that are already there. `fivemforge vanilla at <x> <y>` tells what the game has at the place: ground height, props and doors with their ymap, free room below. Without a height it finds the ground below a roof (`ground`, `roof`). `fivemforge vanilla building <x> <y> --server <server>` lists the buildings there, whether one is a merged block, which collision and occluders belong to it, and how large an interior fits. `fivemforge vanilla view <x> <y> --out views --server <server>` renders N/S/E/W street views, overview, top ortho and a labeled site plan; interiors of the server are drawn as magenta edges, and `--size` sets the width.
2. `fivemforge map atlas <server> [query]` finds custom MLOs, vanilla interiors and zones by name; `fivemforge map refs <server>` lists the coordinates in all scripts and the room each one is in; `--interior <name>`, `--near <x> <y>` and `--resource <name>` narrow it. Encrypted scripts cannot be read and are named under `unread`.
3. `fivemforge new map <name>` or a file from an editor.
4. `fivemforge map build <map.json or file> --out <resource>`.
5. `fivemforge map info <resource> --picture plan.png` and look at the plan: distances, overlaps, names.
   After changing portals, run `fivemforge map routes <resource>` (also accepts a .ytyp or .ytyp.xml).
   Use `--interior main --room kitchen` for one path by name or room index, `--full` for all details.
   Paths list zero-based portal IDs in order from limbo (room 0). A disconnected group can have links inside it.
   A cut portal is the only way into the rooms beyond it. Check those links before deleting one.
   This checks undirected connections only. Check visibility and walking through the openings in the game.
6. `fivemforge check <resource>`, then on the server folder `fivemforge map merge <server>`.
7. In the game: fly around it, stand on it, drive through, come back from 500 m away.

## From an editor, a list or coordinates

`map build` takes the file as it is and recognises the format:

| Source | File |
|---|---|
| Menyoo object spooner | `.xml` with `SpoonerPlacements` |
| Map Editor (Guadmaz) | `.xml` or `.ini` |
| CodeWalker | `.ymap` or `.ymap.xml` |
| scripts and other tools | `.json`, `.lua` or `.csv` lists with model, position and heading or rotation |
| bare coordinates | text lines `x, y, z, heading` with `--model prop_bench_01a` |

```bash
fivemforge map build market.xml --out resources/abc_market
fivemforge map export resources/abc_market/stream/abc_market.ymap --out market.lua
```

Rotation is in degrees as `GetEntityRotation(entity, 2)` gives it. The builder turns it into the quaternion the ymap wants, which is the inverse of the one in world space. Copying the quaternion of a script into a ymap turns every tilted prop the wrong way.

## The spec

```json
{
  "name": "abc_market",
  "import": ["market.xml"],
  "move": {"from": [100, 200, 30], "to": [1700, 3290, 41], "turn": 90},
  "objects": [{"model": "prop_picnictable_01", "at": [1724.5, 3290.5, 41.1], "heading": 100, "lod": 80}],
  "models": {"abc_stall": {"file": "stall.glb", "height": 2.4}},
  "lights": [{"at": [1720, 3290, 43.4], "colour": "#ffd9a0", "reach": 7, "hours": [20, 6]}],
  "cars": [{"model": "speedo", "at": [1716, 3284, 41.3], "heading": 105}],
  "timecycle": [{"name": "int_extlight_small", "from": [1700, 3280, 40], "to": [1730, 3300, 46]}],
  "remove": [{"model": "prop_bin_01a", "at": [1722.4, 3287.6, 41.1], "radius": 0.5}]
}
```

- A light belongs to a model, a ymap cannot hold one by itself. The builder makes an invisible lamp model for each kind of light.
- `cars` are parking spots of the game: a car appears there again and again. A single car that belongs to somebody is a script's job.
- Unknown models are listed in the answer with similar names. They are invisible in the game, and nothing is logged.
- Large maps are split into several ymaps, so each part loads on its own.

## Taking away props of the game

| Way | Good for | Limits |
|---|---|---|
| `remove` in the spec | a few small props | a client script with `CreateModelHide`; collision that is part of the ground stays, and so does the far model |
| `remove` plus `"vanilla": "auto"` | many props, large ones | the forge finds every ymap of your installed game that places them, takes it out and streams it without them; it conflicts with every other resource that edits the same file |

`fivemforge vanilla at <x> <y> <z> <words>` names the model, its exact position, the ymap and the far model. Many maps have newer copies with a prefix (`hei_`, `lr_`, `apa_` ...), and the game uses the newest: `fivemforge data map-twins`. `"auto"` changes them all; `map check` names what is missing (MAP-TWIN). An entity that has a parent keeps its far model in the parent map: remove it there too, or it stays visible from a distance (MAP-FAR). A whole house, with its far models, its collision and the ground under it: `fivemforge map cut <x> <y> <z> --house`.

## Several maps on one server

One file per name wins, whole. Two resources that edit the same game ymap bring back each other's props.

```bash
fivemforge map merge server/resources
fivemforge map merge server/resources --out resources/abc_merged
fivemforge map merge a/stream/x.ymap b/stream/x.ymap --out resources/abc_merged
```

The first line lists clashes: same files, `.ymt` scenario duplicates, models defined twice, two interiors in one spot. The second merges every ymap of the game that several resources edit, the third two files you name. Both fetch the original from your installed game (after `fivemforge vanilla index`; else `--vanilla <file>`) and write one ymap with every removal, move and addition; delete the originals afterwards.

Keep conflicts rare: put additions into a ymap of your own, touch game files only to remove, and start every name with your prefix.

## After a change

A `.ymap` alone: stand far away, then `ensure`. A `.ytyp`, a `.ybn` or an interior: reconnect. On a live server always reconnect, best at a restart. All file types: `fivemforge guide reload`.

Do not ship `INTERIOR_PROXY_ORDER_FILE`: OneSync no longer needs it, and wrong lists cause crashes.

## It does not show up

1. `fivemforge map check <resource>`: names inside and outside, manifest lines, flags, extents.
2. `this_is_a_map 'yes'` is in the manifest, and new ytyps are requested or named in `_manifest.ymf`.
3. The model exists: `fivemforge data props <name>`.
4. Another resource streams the same file: `fivemforge map merge <server>`.
5. The client has the old state: reconnect, and clear the server cache after renaming files.
6. A room built inside a building of the game is blocked by the building's own `ybn`: `map check` cannot see vanilla collision. Override the base, `hi@` and `ma@` files; `fivemforge guide mlo-edit` has the steps.
