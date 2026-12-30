---
title: From your own model to an interior
summary: map mlo --from house.glb finds rooms, doorways and stairs in a model; the names that help it, what it is unsure of, furnishing and doors afterwards
group: maps
keywords: import, glb, fbx, blend, obj, sketchup, blender, model, house, building, convert, portal, room detection, collision
---
```
fivemforge map mlo --from house.glb --picture rooms.png
fivemforge map mlo --from house.glb --out resources/abc_house
```

The first line writes nothing but the picture: rooms in colours, doorways green, windows blue. Its answer names every room with its size, every opening with its width, and under `unsure` what it had to guess. The second line builds it: one model per room, collision with the right sound for each material, portals, an outside. It takes `.glb`, `.gltf`, `.fbx`, `.obj` and `.blend`.

## What the model needs

- Metres and the floor flat. A model in centimetres: `--scale 0.01`. The answer says the size of the whole house: is a door 2 m high?
- Walls with holes for doors and windows. A closed door leaf closes the doorway: name it `door_1` and it is left out.
- A ceiling over every room. Without one a room has no end above, and the answer says so.
- Materials with names that say what they are (`oak floor`, `tiles`, `brick`): they choose the sound of steps and the marks of shots. German and Spanish names work too.

## Names that help

Without names the forge fills the house with air and sees where it stops. A name always wins over what it finds.

| Object in the model | Means |
|---|---|
| `room_bar` | a box around the room `bar`; what is inside belongs to it |
| `portal_bar_hall`, `portal_bar_outside` | a plane in the opening between two rooms |
| `door_1` | a door leaf: left out, a working door is hung there |
| `col_wall` | only collision, not drawn |

An open kitchen is one room with the living room until you say otherwise, and that is right: two rooms only pay when a wall cuts the view.

## Afterwards

`interior.json` in the resource is an ordinary description. Change it and build it again with `fivemforge map mlo <resource>/interior.json --out <resource>`:

- `"kind": "living_room"` in a room furnishes it (`fivemforge map kinds`), `"style"` gives lamps and furniture a look; walls and floor stay those of the model.
- `"type"` of an opening: `arch` stays open, `door`, `glass_door`, `garage_door` hang one.
- `"at"` and `"heading"` move the house. Into the city: `fivemforge map place <resource>/interior.json <x> <y> <z> --out <city>`.

After the model itself changed, run `--from` again with `--force`: `interior.json` is made anew, so keep a copy of what you wrote into it.

## When it finds the wrong rooms

| You see | Reason |
|---|---|
| one room instead of two | the wall between them has a gap, or the opening is as wide as the room: a plane `portal_a_b` |
| a room is missing | its door is closed by a leaf (`door_1`), or a wall is open to the street and the air ran out |
| a window is missing | its pane is solid for the search: give the material a name with `glass` in it |
| everything black in the game | a portal looks the wrong way: `fivemforge map check`, then `flip_portal` in `fivemforge guide mlo-edit` |
