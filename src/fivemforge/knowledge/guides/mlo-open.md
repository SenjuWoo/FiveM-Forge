---
title: Open a building of the game
summary: An interior entered from the street, a room elsewhere with a key press, a building of your own on a lot, a house taken away, openings and windows
group: maps
keywords: open building, enterable, seamless, doorway, cut wall, entrance, teleport, instance, routing bucket, replace house, empty lot, occluder, hi@ collision, far model, place mlo
---
Tried on buildings of an installed GTA V Legacy: every file was read back, walked through on paper and looked at in Blender. Nobody has walked through one in a running game yet: do that first.

All of it needs the game's files once: `fivemforge vanilla index`.

## Which kind

| You want | Command | What changes |
|---|---|---|
| walk in from the street | `fivemforge map open <x> <y> <z>` | the building of the game gets a real opening; the room stands inside its walls |
| a room of any size, reached with a key press | `fivemforge map open <x> <y> <z> --instance` | nothing in the city; the room lies below the map |
| the same, and everybody has it alone | `fivemforge map open <x> <y> <z> --private` | the server puts each player into a bucket of his own |
| a building of your own on free ground | `fivemforge map place interior.json <x> <y> <z>` | props in the way go |
| a building of your own instead of a house | `fivemforge map place interior.json <x> <y> <z> --replace` | the house goes, near by and from afar |
| a hole, a window, a passage | `fivemforge map cut <x> <y> <z>` | only the opening |

From the street is what players like best, and it costs more: the files of the game that you change belong to your resource alone, and no other map may change them too. A room elsewhere never clashes with anything.

## From the street

1. Stand on the street before the wall, look at it, copy your coordinates. A pasted `vector4(...)` works and tells the direction too.
2. `fivemforge map open 465.2 -1879.4 26 --picture wall.png` writes nothing. It names the building, the wall, the room that fits and shows a red frame. The wrong wall: other coordinates, or `--heading` with the direction somebody looks who walks out.
3. `fivemforge map open 465.2 -1879.4 26 --windows 1 --out resources/abc_shop`. `--width 2.2` makes a double door, `--room 6x5` another size, `--interior my.json` takes rooms you described yourself; one of them needs a door to `outside`.
4. `walked_through` in the answer has one line for each thing that goes wrong with such buildings. All have to be `true`.
5. `fivemforge map view resources/abc_shop --world --out pictures`: from the street, at the door, through it, inside, looking out, from far away.
6. Change `interior.json` in the resource, then `fivemforge map open resources/abc_shop` builds it again.

What it changes, and what you miss when you do it by hand:

| File | Without it |
|---|---|
| the model of the building, every level of detail | the wall is closed again from a few metres away |
| decals and lit windows on the wall | dirt or a poster hangs in the open door |
| `name.ybn`, `hi@name.ybn`, `ma@name.ybn` | an invisible wall, or bullets that hit air |
| the occluders | the room vanishes while the camera turns |
| props before the door, in every copy of the map | a bin stands in the way, or there are two of it |

The far model stays as it is: from there a door is a few pixels.

## A room elsewhere

`--instance` and `--private` make a room under the map and a script with a key press on both sides. The server checks the distance and does the move. With `--private` it sets the routing bucket; items and doors inside belong to that bucket.

## A building of your own

`fivemforge map place` takes an `interior.json`, the folder of an interior or the name of a model. The point is its middle; the height comes from the ground. It refuses a slope that is too steep and a house in the way, and says what to do. After a change of the interior: `fivemforge map place <resource>`.

## A house goes

`fivemforge map cut 75 -1970 20.8 --house` names the house and its size. The game has no single houses: one model holds a row of them. The forge takes out the triangles of one, in the model, the far models, the collision and the occluders, removes what hung on it and closes the ground. Houses up to 45 m; a block of the centre is refused. What stays is the glow of a street lamp seen from afar: it lies in a `lodlights` map of its own.

## Only an opening

`fivemforge map cut 465.2 -1879.4 26 --width 2 --height 2.3 --out resources/abc_hole`. `--sill 0.9` begins above the ground, `--depth` goes further in. Several at once, each with its own size:

```json
[{"at": [465.2, -1879.4, 26], "width": 2}, {"at": [461.8, -1882.1, 26], "width": 1.4, "height": 1.2, "sill": 0.9}]
```

Behind most walls of the game is nothing: one sees through the building and the street behind it. For a file of your own: `fivemforge map cut wall.ydr 0 0 0 --heading 180 --out open.ydr`, in the coordinates of the file.

## What hides things

An occluder is a shape no player sees; the game does not draw what lies behind it. In a building that used to be closed it is right, in a room it makes walls vanish while the camera turns. `fivemforge map occluders <resource>` finds those in your interior, `--out` writes the maps without them. `map open` and `map place` do it by themselves.

## What check says

| Rule | Means |
|---|---|
| MAP-TWIN | a copy of the map (`hei_`, `lr_` ...) still has the old state |
| COL-HI | one collision file was changed and its finer twin was not |
| COL-DOOR | something solid stands in a door to the outside |
| MAP-OCCLUDER | an occluder stands in a room |
| MAP-FAR | a building was taken away and shows again from a distance |
| MLO-GAP | one can look out of the room where no opening is |
| MLO-ROOMBUDGET | a room is heavier than nine in ten rooms of the game |

## In the game

Start the resource, reconnect, then: walk in and out, turn around inside, shoot at the edge of the door, walk 200 m away and look back. Things the forge cannot see: whether the game takes the copy of the map the forge took for the newest, how it sounds inside, and whether peds find the way in.
