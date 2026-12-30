---
title: Interiors of your own (MLO)
summary: From a description of rooms to a finished interior: spec, materials, openings, stairs, lights, entity sets, checks
group: maps
keywords: mlo, interior, room, portal, shell, custom interior, house, shop, build interior, timecycle, limbo, doors, windows, stairs, entity set
---
`fivemforge map mlo` builds the whole thing: closed walls with thickness, frames, skirting, stairs, textures, collision with a room number in every floor, portals, lights, doors, ytyp, ymap, manifest and a test script. The result imports into Sollumz and passes the rules the game's 391 interiors pass. Loading in the game was not tested.

A furnished bar, police station or house by name: `fivemforge guide mlo-ready`. From your own model: `fivemforge guide mlo-from-model`. Not sure what you need: `fivemforge guide mlo-which`.

## Order of work

1. `fivemforge new mlo <name>`, then edit `interior.json`. For `at`, `fivemforge vanilla at <x> <y> --square 20` tells the ground height, the doors near and where there is free room below ground.
2. `fivemforge map mlo <name>/interior.json --out <name>`: the answer lists clear room sizes, door positions and notes.
3. `fivemforge map info <name> --picture plan.png`: check the layout.
4. `fivemforge map view <name> --out pictures`: one picture per room, each storey from above without its ceiling, the house from outside. Look at every one. After `fivemforge vanilla index` the props of the installed game are in them, else blue boxes. `--room bar` turns round in one room.
5. `fivemforge check <name>` and `fivemforge test <name>`.
6. Into the city: `fivemforge map place <name>/interior.json <x> <y> <z> --out <resource>` puts it on the ground, `fivemforge map open` behind a wall of the game: `fivemforge guide mlo-open`.
7. On the server: `/<name> in`, walk through every door, look back through every opening, `/<name> set <set> on`.

## The spec

Plan coordinates are metres on the floor plan, x to the east, y to the north. `at` places the plan's [0, 0] in the world at floor height, `heading` turns the building around it. Rooms share walls: `at` and `size` run along the middle of the walls, so 8 x 6 with 0.2 m walls is 7.8 x 5.8 inside.

```json
{
  "name": "abc_bar", "at": [1740, 3270, 41.1], "heading": 30, "height": 3, "wall": 0.2,
  "materials": {"wall": "plaster #8a9a86", "floor": "wood_floor"},
  "rooms": {
    "bar": {"at": [0, 0], "size": [8, 6], "walls": {"north": "brick"}, "objects": [{"model": "prop_table_03", "at": [5, 2]}]},
    "hall": {"at": [8, 0], "size": [4.4, 7.5]},
    "office": {"outline": [[0, 0], [12.4, 0], [12.4, 7.5], [8, 7.5], [8, 6], [0, 6]], "level": 1, "floor": "carpet"}
  },
  "openings": [
    {"type": "double_door", "from": "bar", "to": "outside", "side": "south", "at": 2.2},
    {"type": "arch", "from": "bar", "to": "hall"},
    {"type": "window", "from": "office", "to": "outside", "side": "south", "count": 3, "width": 2}
  ],
  "stairs": [{"from": "hall", "to": "office", "at": [11.6, 0.9], "direction": "north"}],
  "entity_sets": {"christmas": {"on": false, "objects": [{"model": "prop_xmas_tree_int", "at": [6.8, 4.8]}]}}
}
```

| Field | Meaning |
|---|---|
| room `outline` | any shape as a list of points, instead of `at` and `size` |
| room `level` or `z` | storey number, or the floor height in metres |
| room `walls`, `floor`, `ceiling`, `skirting`, `frame`, `trim` | materials; `false` leaves skirting or trim out |
| room `kind`, `style`, top-level `style`, `wear` | furnishes the room, see `fivemforge map kinds` and `fivemforge guide mlo-ready` |
| room `lower` | another material on the lower 1.1 m of the walls |
| room `blocks` | solid boxes such as counters and pillars: `{"from": [x, y, z], "to": [x, y, z], "material": "wood"}` |
| room `lights` | `"auto"`, `[]` for none, or a list, see below |
| room `timecycle` | a timecycle modifier, for example `int_extlight_small`; `fivemforge data timecycles int` lists more |
| opening `type` | `door`, `double_door`, `glass_door`, `secure_door`, `cell_door`, `vault_door`, `lift_door`, `garage_door`, `big_garage_door`, `arch`, `window`; `at` is metres along the wall, without it the middle |
| opening `width`, `height`, `sill`, `count`, `material` | size in metres, height of the lower edge, how many side by side |
| opening `model` | a door of the game, for example `v_ilev_ph_gendoor004`, instead of a generated one |
| opening `locked`, `hinge` | state at the start; `left` or `right` |
| object `at` | [x, y] puts it on the floor, [x, y, z] sets the height |
| object, more | `heading` or `rot` [pitch, roll, yaw], `room`, `lod`, `tint`, `scale`, `dynamic` (can be pushed), `static` (a door leaf that stays put) |
| `lifts` | `[{"Ground floor": "lift", "First floor": "lift_up"}]`: rooms where E takes players to the next floor |
| `outside` | `{"wall", "roof", "trim", "base", "parapet"}`, or `false` when it goes into an existing building or below ground |
| `entrance`, `inside` | without a doorway to the street: the place [x, y, z, heading] in the world where a key press takes players in, and the spot [x, y] of the plan where they arrive |
| `private` | true: with an `entrance`, everybody who goes in has the interior alone (a routing bucket per player, set by the server) |
| `seen` | metres from which the interior is drawn, 20 to 500 (120); `map open` sets it so that the open door is never empty |
| `models` | your own meshes as props, as in `fivemforge guide props` |

In a room, x and y of objects, lights and blocks are those of the plan, not counted from its corner; heights count from the floor of that room, on every storey. Top-level `objects` and entity sets name their `room`, or count from the zero of the plan. What ends up outside its room is listed in `notes`.

| Light | Values |
|---|---|
| `at` | [x, y] hangs it at the ceiling, [x, y, z] sets the height |
| `fixture` | `panel` (the default, a shining plate of 0.6 x 0.6 m), `tube`, `downlight`, `pendant`, `bulb` (9 cm), `none` (only the light, for a lamp model of your own) |
| `kind`, `direction`, `cone` | `spot` or `point`; [0, 0, -1] is down; [inner, outer] in degrees |
| `colour`, `intensity`, `reach` | half of the game's lights have an intensity up to 10 and reach 2 m, one in ten goes above 32 and 6 m |
| `shadows`, `hours`, `flashiness` | `true` costs most; [20, 6] is on from 20:00 to 06:00; a flicker number, 0 is steady |

Materials are names with an optional colour and age (`brick #7a4030 worn`, or `filthy`), or your own images: `{"texture": "wall.png", "normal": "wall_n.png", "size": 2, "collision": "BRICK"}`, `size` in metres of one repeat. A wrong name lists the possible ones.

## Changing an interior that exists

The build is repeatable: change the spec, run it again. It replaces its own files and leaves `client/` and `server/` alone, once written they are yours. To move the interior change `at`. A rebuild drops files of the old build the new spec no longer makes (a room removed from `interior.json` takes its old `<name>_<room>.ydr` with it); with `--force` this also covers a resource whose `.mapbuild.json` record is missing, removing untracked `stream/<name>_*` files of this build's own prefixes while other names stay.

Somebody else's interior: `fivemforge guide mlo-edit`. Objects, light, sets, openings and rooms with `map edit`, walls and floors with `asset script`. A finer model can also replace a generated room: export it with the same file name, keep the origin.

## What every interior needs

- Room 0 is `limbo`, the outside. No real room there.
- Each entity belongs to one room or to one portal, never both. Doors and window panes belong to the portal.
- A portal has four corners in one plane. Its front (corners counter-clockwise) faces the room in `roomTo`. A reversed one makes the outside flicker or a room vanish.
- Every opening has a portal. Without one the next room is black until you stand in it.
- The number in the collision's floor is the index of the room. Wrong numbers: everything disappears at some angles. `map check` finds rooms without a floor of their own and holes in a doorway (MLO-FLOOR).
- One ymap per interior, its name ends in `_milo_`, contentFlags with 8 in it.
- Room and archetype names carry your prefix, they are global keys.

## Size

| Of the game's interiors | half | nine in ten | 99 in 100 |
|---|---|---|---|
| triangles placed | 75,000 | 379,000 | 1,290,000 |
| different models | 48 | 184 | 336 |
| lights | 36 | 293 | 1,039 |
| textures in memory | 9 MB | 40 MB | 109 MB |

`fivemforge map budget <resource>` puts an interior beside these numbers, room by room. Split the shell by room. One shell in limbo is always drawn, and the portals do nothing. Lights with shadows cost most: a few per room.

## Enhanced

A new interior from a resource crashes the client of FiveM for GTAV Enhanced in every published reproduction (github.com/citizenfx/rfc/discussions/457, open on 2026-12-24), although some servers run converted packs. That is why `map mlo` writes Legacy files only. `--edition both` adds the converted copies for a test. On Enhanced players may also fall through on the first visit, because its collision is not loaded in advance: freeze them until `HasCollisionLoadedAroundEntity`, as the generated script does.

## Selling it

Asset escrow does not encrypt `.ymap` and `.ybn` files, and buyers need them open to move or merge the map:

```lua
escrow_ignore { 'stream/**/*.ymap', 'stream/**/*.ybn', 'shared/*.lua' }
```

## What `map mlo` does not make

| Missing | You notice | Made by |
|---|---|---|
| audio occlusion (`<number>.ymt`) | street noise inside, voices through walls | `fivemforge map occlusion <resource>`, with the echo of the rooms; again after every move, the number holds the position. `guide place-sounds#rooms` |
| navmesh (`.ynv`) | peds of scripts cannot find a way inside; players notice nothing | CodeWalker; clerks and walks along points need none: `fivemforge guide mlo-ready#people-inside` |

The occlusion file is compared with those of the game, not heard.
