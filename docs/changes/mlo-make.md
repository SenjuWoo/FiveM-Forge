# Interiors by name, from your model, and larger changes

New for a user:

- `map mlo --kind police_station --style modern --name abc_police --out <resource>`: a furnished building from one line. 8 buildings (police station, hospital with a
  lift, house with garage and terrace, nightclub with a basement, workshop, restaurant, bank, hideout), 44 rooms, 8 styles. `map kinds` lists them; words in German and
  Spanish work. `--wear 0.6` makes it old.
- In a description each room can have `"kind"` and `"style"`: furniture of the game goes in, ways and doors stay free, what found no place is said.
- `map mlo --from house.glb` (also fbx, obj, blend): finds rooms, doorways, windows and stairs in a model. Names (`room_bar`, `portal_bar_hall`, `door_1`) win over what it
  finds. Without `--out` it is a plan with a picture that says what is unsure.
- New doors by type: `glass_door`, `secure_door`, `cell_door`, `vault_door`, `lift_door`, `garage_door`, `big_garage_door`.
- `"lifts"`: rooms where E takes players to the next floor.
- Lamps: `tube`, `downlight` and `pendant` beside `panel` and `bulb`. Materials: `leather`, `fabric`, and the words `worn` and `filthy`. `lower`: another material on the
  lower part of the walls.
- `map edit` can also `flip_portal`, `move_portal`, `remove_portal`, `rename_room`, `room_box`, `remove_room`, hang a `light` that shines, and add an `occluder`. The last way
  into a room is not removed by accident; the floors of the collision get the new room numbers.
- `map occlusion <resource>`: echo of each room, the street muffled by walls and doors.
- `map budget <resource>`: each room beside the 391 interiors of the game, the heaviest models, what to make lighter.
- `map water <x> <y> <height> --pool 12x6 --out <resource>`: water to swim in, several places in one resource.
- Guides: `mlo-which` (which kind of interior do I need), `mlo-ready`, `mlo-from-model`; `mlo` and `mlo-edit` know the new fields.
- `plan` has eight new routes; wishes for a navmesh, road paths or terrain get the honest answer and what works instead.

Better:

- Textures are painted once per PC: the first build with new materials takes longer, later ones seconds.
- `map check` no longer reports a hole in a doorway when two floors are a tenth of a millimetre apart.
- A material with a word too many is refused instead of read wrong.

Not made: navmesh (`.ynv`), road paths (`.ynd`), changes of the game's terrain, textures above 512 px, stairs that turn in one piece (a landing room between two stairs does it).

Not tested: everything that needs the game itself: loading, lifts, doors before a car, hearing the rooms, water inside of an interior.

For the documents: `docs/ARCHITECTURE.md`, maps: `ready` (by name), `furnish` and `floor` (what stands where), `rooms/*.json` (kinds, sets, styles, buildings), `brought` and
`blender/rooms.py` (from a model), `rework` (larger edits), `water`, `do/{kinds,sound,budget,water}`.
