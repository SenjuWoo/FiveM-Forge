---
title: Furnished rooms and buildings by name
summary: map mlo --kind and map kinds, styles, wear, own mixes, lifts, basements, balconies, garages, sound, water, people inside
group: maps
keywords: furnish, furniture, ready made, bar, police station, hospital, house, apartment, style, wear, lift, elevator, basement, balcony, terrace, garage, water, navmesh
---
`fivemforge map mlo --kind police_station --style modern --name abc_police --out resources/abc_police` builds the whole house: walls, floors, lamps, doors, stairs and furniture that leaves the ways free. `fivemforge map kinds` lists 8 buildings, 44 rooms and 8 styles, `fivemforge map kinds bar` says what stands in one. Words in German and Spanish work too. `--wear 0.6` makes walls and floors old, 1 is filthy.

The furniture is of the installed game. Which piece stands where is decided by the name of the interior: the same name gives the same room, another name another one.

## Change it

The build writes its description to `interior.json` in the resource. Change it and run `fivemforge map mlo <resource>/interior.json --out <resource>` again. Each room has a word for what it is:

```json
{
  "name": "abc_club", "at": [1740, 3270, 41.1], "style": "dark", "wear": 0.3,
  "rooms": {
    "club":   {"kind": "nightclub", "at": [0, 0], "size": [16, 12], "height": 4.2},
    "wc":     {"kind": "toilets", "at": [16, 0], "size": [5, 4], "style": "worn"},
    "office": {"kind": "boss_office", "at": [16, 4], "size": [6, 8]},
    "store":  {"at": [0, 12], "size": [6, 5]}
  },
  "openings": [
    {"type": "double_door", "from": "club", "to": "outside", "side": "south"},
    {"type": "door", "from": "club", "to": "wc"},
    {"type": "secure_door", "from": "club", "to": "office", "locked": true},
    {"type": "door", "from": "club", "to": "store"}
  ]
}
```

A room without `kind` stays empty. Objects, lights and materials that you write yourself stay as they are, the furniture goes around them. What found no place is listed under `furnished`: make the room larger or leave it. All fields: `fivemforge guide mlo#the-spec`.

## Storeys, lifts, basement, balcony, garage

| You want | Write |
|---|---|
| a second storey | `"level": 1` in its rooms, and a stair: `"stairs": [{"from": "hall", "to": "landing", "at": [2, 1], "direction": "north"}]` |
| stairs that turn | a landing room at half height (`"z": 1.6`) between two stairs |
| a basement | `"level": -1`; the stair goes from the basement up |
| a lift | a room of the kind `lift` with the same `at` on every storey, a `lift_door` to each hall, `"lifts": [{"Ground floor": "lift", "First floor": "lift_up"}]`. Inside, E takes you to the next floor |
| a balcony or terrace | a door on level 1 to `outside` above the roof of a lower room; `"outside": {"parapet": 1.0}` is the railing |
| a window with a view | `{"type": "window", "width": 3, "sill": 0.3, "height": 2.2}` to `outside`, `count` puts several side by side |
| a garage a car drives into | `garage_door` (3 m) or `big_garage_door` (4.5 m) to `outside`; it opens before a car like a door of the game |
| cells, a vault | `cell_door`, `secure_door`, `vault_door`; `"locked": true` at the start |
| a glass front | `glass_door`, and windows with a low `sill` |

## Sound

`fivemforge map occlusion <resource>`: each room gets the echo of its size, the street is muffled by walls and doors. Run it again after a door, a portal or the place of the interior changed.

## Water

`fivemforge map water <x> <y> <height> --pool 12x6 --out resources/abc_water` puts water at a place, the height is its surface. Edges are whole metres along the axes of the map, so let it reach into the walls of the basin. A server can load one list of water: all pools go into this one resource. That it shows inside of an interior was not seen in a game yet.

## People inside

Players walk anywhere. Peds of scripts look for their way on a navmesh, and an interior of your own has none; the forge does not make one.

- A clerk, guard or barkeeper who stands needs none: place him, freeze him.
- A walk along points needs none either: `TaskGoStraightToCoord` from point to point, one point in the middle of each door (`fivemforge map doors <resource>` lists them).
- Only free walking and chases need a `.ynv`, made in CodeWalker.

## Look at it

`fivemforge map view <resource> --out pictures` draws every room, `--room bar` turns round in one. `fivemforge map budget <resource>` compares its weight with the interiors of the game.
