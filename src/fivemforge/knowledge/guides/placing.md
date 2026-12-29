---
title: Placing things in the game and getting them into your files
summary: Props, peds, vehicles, zones and points placed by hand in the running game, copied coordinates, and the way back into config.lua or a map
group: server
keywords: place, placement, gizmo, props, peds, npc, vehicle, zone, sphere, coordinates, coords, vector3, vector4, copy, inspect, hide, remove prop, /forge, editor, map, config
---
Works on a server on this PC that `fivemforge server create` made and `fivemforge dev` started. What you place is seen by you alone, collides with nothing and changes no file until `live place apply` writes it.

## In the game: `/forge`

| In the chat | Does |
|---|---|
| `/forge` | look at things: name, coordinates, which script made it. `1` copies the point, `2` where you stand, `3` the name, `4` all as JSON, `5` places the same again, `Delete` hides a prop of the map |
| `/forge prop_bench_01a` | a prop where you aim. The name of a ped or a vehicle works the same |
| `/forge zone till` | a box, for a target or a trigger. `/forge sphere till`, `/forge spot spawn`: a ball, a point with a direction |
| `/forge list`, `edit 3`, `remove 3`, `undo`, `clear` | what is placed |
| `/forge resume` | brings back what was placed before the last restart |

While something is being placed:

| Key | Does |
|---|---|
| `F` | the mouse on or off: pull the arrows of the gizmo |
| `R` | move, turn, and for zones the size |
| Arrows, `Page Up`, `Page Down` | the same by hand, away from the camera and to its sides; hold a key to go on. Always works, also where the client has no gizmo |
| `Q` `E` | turn left and right |
| `Tab` | step: 0.01, 0.1 or 1 metre, 1, 5 or 15 degrees |
| `G` | down onto the ground |
| `Z` `Y` | undo, redo |
| `C` | copy it as a line of Lua |
| `Enter` `Backspace` | keep it, or throw it away |

Peds, vehicles and spots stand upright: they keep only a heading, and their point is the one on the ground, as `CreatePed` and `CreateVehicle` take it. The middle of a zone is its centre, as `ox_lib` and `ox_target` want it.

Every confirmed step is saved on this PC at once, up to 200 things for each player. A preview ends by itself after 5 minutes without a key.

## Into your files

```
fivemforge live place apply --to resources/[local]/shop/config.lua --name props --dry-run
fivemforge live place apply --to resources/[local]/shop/config.lua --name props
```

A Lua file says where the list goes. Only the lines between the two marks are ever replaced:

```lua
Config.Props = {
    -- forge:begin props
    { model = 'prop_bench_01a', coords = vector3(215.0, -820.0, 30.7), rotation = vector3(0.0, 0.0, 90.0) },
    -- forge:end
}
```

- `--kind ped` writes only the peds, so peds, zones and props can go into blocks of their own. When a list holds several kinds, each row says which: `kind = 'zone'`.
- Zones become `{ name, coords, size, rotation }`, spheres `{ name, coords, radius }`, spots, peds and vehicles `{ coords = vector4(...) }`.
- A file that does not exist yet is made, and the answer says how a script reads it.
- `--to map.json` puts props into a map made with `fivemforge new map`, in a list of their own beside it; hidden props go into `remove`. Then `fivemforge map build` makes the ymap, and everybody sees them. Choose this for things that always stand there: a prop in a map costs no script.

The configuration is only data. A script has to use it: `fivemforge guide npcs` for peds, `fivemforge guide props` for objects, `fivemforge recipe` for zones.

## From the command line

The same words, for an agent or when you know the numbers. `--player 2` names the player when several are there.

```
fivemforge live place prop_roadcone02a --at 215 -820 31 --heading 90
fivemforge live place set --rot 0 10 90
fivemforge live place confirm
fivemforge live place zone till --size 2 1 2
fivemforge live place hide
fivemforge live place edit 1
fivemforge live place list --out scene.json
fivemforge live place load scene.json
```

`--rot` is pitch, roll and yaw as `GetEntityRotation(entity, 2)` gives them. `list` shows eight rows, `--limit 32` more, `--out` all of them. Loading needs an empty session, and a load that fails leaves nothing behind. The file is `{"format": "forge-place-v1", "items": [{"model": "prop_roadcone02a", "at": [215, -820, 31], "rot": [0, 0, 90]}]}`.

## Send an event as a player

```
fivemforge live event shop:server:buy --args '["bread", 1]'
fivemforge live event shop:server:buy --args '["bread", 1]' --hostile
```

The connected player's game sends it, so `source` is real. The answer holds what the server printed. `--hostile` sends it again with values nobody expects in each place: nothing, NaN, endless, -1, a half, far too much, a table, a very long text, and twice at once. A script error is a check that is missing: `fivemforge guide security`. An event that prints nothing may still have given money: compare it before and after.

## When it does not work

- `/forge` says nothing: `forge-live` is not installed or refuses. `fivemforge live install <server>`, then read the server log.
- No gizmo after `F`: this client does not offer it. The keys do the same. It was tried on neither edition by the forge itself.
- `Ctrl+V` pastes something old: click into the game once, copy again.
- A model does not appear: its resource has to be started first.
