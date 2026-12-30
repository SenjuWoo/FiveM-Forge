# Interiors you walk into from the street

New for a user:

- `map open <x> <y> <z>`: stand before a wall of the game, copy your coordinates, get a door in it and a room behind. Without `--out` it is a plan: the building, the
  wall, the room that fits, the objects that go; `--picture wall.png` shows the wall with a red frame. With `--out` it is a resource. `--windows`, `--room 6x5`, `--width`,
  or rooms of your own with `--interior my.json`. `map open <resource>` builds it again after `interior.json` was changed.
- The opening goes through everything the building has: the model in every level of detail, dirt and lamps on the wall, all its collision files, the occluders, objects
  before the door in every copy of the map. The answer says for each of them whether it is open (`walked_through`).
- `map open ... --instance`: the classic kind, a room under the map with a key press at the door. `--private`: every player has it alone (routing bucket, set by the server).
- `map place <interior.json, resource or model> <x> <y> <z>`: puts it on the ground with the door where you want it; objects in the way go, a slope or a house in the way
  is said. `--replace` takes that house away.
- `map cut <x> <y> <z>`: only an opening, a window (`--sill`) or a passage, several at once, at any angle; also in a `.ydr` or `.ybn` of your own.
- `map cut <x> <y> <z> --house`: one house out of a row goes, near by, from afar and its collision, and the ground is closed.
- `map occluders <place or resource>`: finds what makes walls vanish while the camera turns, and writes the maps without it.
- `map view <resource> --world`: pictures of a map in the city around it: from outside, at the door, through it, inside, looking out, from far away.
- `map check` knows six more mistakes: COL-HI, COL-DOOR, MAP-OCCLUDER, MAP-FAR, MLO-GAP and MLO-ROOMBUDGET. MAP-TWIN knows every kind of copy (`hei_`, `lr_`, `apa_` ...).
- `"vanilla": "auto"` in a map finds and changes every map of the game that places what you take away. `map merge --out` joins the changes of a whole server.
- Tables: `data map-twins`, `interior-problems`, `interior-budgets`, `interior-rules`, `light-flags`, `bound-types`. Guide: `guide mlo-open`.

Repaired:

- `map view` shows a whole storey from above; its edges were cut off.
- `map info` says the names of game models and parent maps instead of `hash_...`.

Needs: an installed GTA V Legacy (`vanilla index`), Blender for the pictures (`--world` takes about 6 GB of free memory).

Not seen in a running game yet: loading, the walk through the door, which copy of a map the game takes, sound.
