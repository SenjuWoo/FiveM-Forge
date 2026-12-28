---
title: Testing on a running server and in the game
summary: Drive a development server and the game of a connected person with commands: restart and read errors, run Lua, spawn, move, tune handling, take pictures, measure
group: server
keywords: live, place props, prop editor, test in game, F8, console, screenshot, resmon, profiler, performance, lag, hitch, debug, restart resource, teleport, spawn, handling, second client, developer mode, animation prop, ptfx, particle effect, hot push, live tuning, bone matrix, GetPedBoneCoords, GetEntityMatrix
---
Go up this ladder and stop where the question is answered:

| Step | Command | Needs |
|---|---|---|
| Files | `fivemforge check`, `fivemforge test`, `fivemforge boot` | nothing |
| Server code of one resource in the genuine engine | `fivemforge real` | the server build |
| The real server reads the folder | `fivemforge server scan` | the server build |
| Server scripts run, with their dependencies | `fivemforge server start`, then `live restart`, `live errors`, `live lua` | the owner's licence key, no player |
| Client scripts, models, UI in the game | `fivemforge live ...` | a person with the game, connected |
| Every asset of a resource, measured in the game | `fivemforge probe`: `fivemforge guide proof probe` | a person with the game |

There is no FiveM client without the game, so nobody can automate the last step. A person starts the game and joins with `connect 127.0.0.1` in F8; from there the forge works alone.

## Set it up

```
fivemforge live install myserver
fivemforge server start myserver
fivemforge live players
```

`live install` puts the resource `forge-live` into `resources/[dev]` with a new random token and two lines into `server.cfg`. It runs any code it is given, so it refuses a server that others can reach, that is listed, or that has more than 10 slots. `fivemforge live remove myserver` takes everything out again; do that before the server is shared, copied or opened.

## The loop

`fivemforge live restart shop` rescans the manifest, restarts the resource, listens for 3 seconds and returns the errors of the server and, when the game runs on this PC, those of its log. `fivemforge live errors` gives what is new since the last time.

| Question | Command |
|---|---|
| Where does the player stand? | `fivemforge live where` gives a `vector4` to paste |
| What is the crosshair pointing at? | `fivemforge live look` raycasts hit coords, normal, model, interior and room |
| Save issues while walking around | type `/pin <note>` in game, then `fivemforge live pins --clear` saves pictures and places in `.fivemforge/pins` or `--out <folder>`; only pins that were saved are cleared |
| What does this value hold? | `fivemforge live lua "GlobalState.weather"`, in the game: `--player 1` |
| Which entities are around, who owns them? | `fivemforge live entities --kind vehicle --near 50`, then `live entity <net>` |
| Go there | `fivemforge live tp 215.8 -810.1 30.7`, `live tp waypoint`, `live tp player 2` |
| A vehicle, ped or object to try | `fivemforge live spawn sultan --enter`, `live clear` removes what was spawned |
| Preview a prop attached to a bone | `fivemforge live attach prop_ld_flow_bottle --bone PH_R_Hand --pos 0 0 0 --rot 0 0 0 --out hand.jpg`, `--clear` removes it |
| Preview an NPC with scenario/anim | `fivemforge live ped s_m_y_cop_01 --scenario WORLD_HUMAN_COP_IDLES --out npc.jpg`, `--clear` removes it |
| How does it look? | `fivemforge live shot` (or `--at x y z --look x y z`); `fivemforge live orbit x y z` captures 5 angles |
| Does the car feel right? | `fivemforge live handling fInitialDriveForce=0.32`, drive, repeat |

Lua given to `live lua` may be an expression or a block with `return`, and may use `Wait`. It runs inside `forge-live`: locals of your resource are not visible, exports, events and state are.

A picture shows the game without the pages of resources. For those, `fivemforge ui <resource>` or the person looks. Handling changes last until the vehicle is gone, and some values are read only when a vehicle is created; put what feels right into `handling.meta`.

Restarting a resource that streams a map while somebody stands in it can crash that game. Teleport away first. Changed `.ytyp` files need a reconnect.

## Tune animation props and particle effects live

For prop placement on an animation or a particle offset (`ptfx`), keep the loop on one resource and print numbers from the game instead of judging screenshots:

1. Commit the change you want to test. Uncommitted edits never go up.
2. Hot push it while the person stays connected. On the local development server `fivemforge live restart <resource>` restarts only that resource and returns its errors. On a server reached through the mailbox `fivemforge server mailbox push --server . --since live --base /resources` restarts only the resources whose files changed; Lua, JS and UI edits are allowed with players online. Streamed assets (`.ycd` animation files, models, textures, maps) need 0 players online, so wait for an empty server when the animation asset itself changed; a Lua-only offset edit does not. A project with its own `live.py push --with-players` follows the same idea. Connected clients reload the restarted resource, so the person can run `/e <emote>` again without reconnecting.
3. Probe with small read-only client Lua: `fivemforge live lua --player 1 "<lua>"` on the local server, or `fivemforge server mailbox client-lua <connection> 1 --server . --code "<lua>"` through the mailbox. Use `GetEntityMatrix`, `GetPedBoneCoords`/`GetPedBoneIndex`, `GetEntityCoords`, and for particles `StartNetworkedParticleFxLoopedAtCoord`/`DoesParticleFxLoopedExist` results: return the entity matrix, the ped bone's world frame, the computed offset, and every particle handle and the coordinate it was started at. Compare those values with the target, change the offset in Lua, push again.
4. Verify the live tag matches what you pushed before testing against it: `git rev-parse live` is the commit the server is running, and `fivemforge server mailbox compare --server . --since live` reports `matching`. Move `live` forward only after the in-game test passes; keep each tuning step as its own commit so `--since live` is the last accepted state, not the previous guess.

Entity matrices and bone frames are faster and more reliable than screenshots for prop offsets: a screenshot can hide a few centimetres of clipping or floating. A looped particle keeps its handle until `StopParticleFxLooped`; printing the handle and start coordinate shows whether the offset or the lifetime is wrong. A fancier new effect can be started at the same coordinate next to the old one and stopped once the new handle looks right.

## Place props with a connected builder

Reinstall `forge-live` on the development server after upgrading the forge. Aim at a surface and run `fivemforge live place prop_roadcone02a`. Give `--player 2` on each command to target a specific builder. A missed ray needs a new aim or explicit coordinates.

```
fivemforge live place prop_roadcone02a --at 215 -820 31 --heading 90
fivemforge live place set --rot 0 10 90
fivemforge live place snap
fivemforge live place undo
fivemforge live place confirm
fivemforge live place edit 1
fivemforge live place cancel
fivemforge live place list --out scene.json
fivemforge live place clear
fivemforge live place load scene.json
```

In the game, tap arrows for world X/Y, Page Up/Down for Z and Q/E for yaw. Tab cycles 0.01/0.1/1 m and 1/5/15 degrees. G snaps to loaded ground. Z undoes one edit (64 steps). Enter confirms. Backspace cancels. Use `set --at X Y Z` for the exact pivot, `--rot PITCH ROLL YAW` for degrees in order 2, or `--heading` to set yaw with zero pitch and roll.

`list` shows the preview, confirmed rows and a Lua snippet for the preview or last row. Use `--limit 32` for all rows. `edit N` reopens a confirmed row, starting at 1. `remove` deletes the last confirmed prop. Export writes **all confirmed rows only** to a new file. Load into an empty session. A failed load rolls back. JSON format `forge-place-v1` has an `items` array of `{ "model": "prop_roadcone02a", "at": [215,-820,31], "rot": [0,0,90] }`.

Up to 32 frozen, non-colliding props are local to one client. Export before leaving. A preview cancels after 5 minutes without edits. Confirmed props clear after 30 idle minutes or on resource stop. A saved file never modifies a map by itself.

## Measure

```
fivemforge live perf --seconds 20
fivemforge profile .fivemforge/profiles/<file>.json --resource shop
fivemforge profile after.json --compare before.json
```

`live perf` records the profiler of the server and the frame times of the game. The table charges each resource for its own work, not for the exports of others it calls. Goals: 0.02 ms per frame or less when nothing happens, under 1 ms for a server handler. The server has 50 ms per tick. What to change: `fivemforge guide performance`.

By hand, in the server console or in F8: `profiler record 500`, wait, `profiler saveJSON run.json`. On a server the file lands in the server folder. `resmon true` in F8 shows the same per resource, live.

`server thread hitch warning` names a thread, not a resource. `svMain`: a script or a database callback, record a profile. `svSync`: too many entities. `svNetwork`: too much traffic or a slow line.

## Developer mode of the client

`resmon`, `strdbg`, `netgraph` and other commands answer `Access denied` until developer mode is on. Legacy: start the game with `FiveM.exe +set moo 31337`, or use a Beta or Latest client. Enhanced: `sv_devMode true` in server.cfg, which every new Enhanced server of the forge has.

- UI: `nui_devtools` in F8, or http://localhost:13172 in a browser while the game runs.
- Automated NUI inspection: `fivemforge live ui list`, `live ui shot --page <name> --out nui.png`, `live ui eval "document.title"`, `live ui errors` (errors from the moment it connects; reload the page to see those of its start).
- Two players on one PC (Legacy): a second client with `FiveM.exe -cl2`. Both have the same identifiers.
- Client log: `FiveM.app/logs/CitizenFX_log_*.log`. `fivemforge server logs --file <log>` explains it.

## What to ask the person

Write them a short list with one action and one question per line, for example: "Stand at the shop door and press E. Does the menu open, and can you close it with Escape?" Take pictures and errors yourself in between. What nobody has seen in the game, report as not tested.

When they have to come back after a resource restart, ask them to close FiveM completely and start it again. F8 `disconnect` then `connect` can stick on `Waiting for game to shutdown`; if it does, end `FiveM.exe` in Task Manager and launch it again. Do not rely on F8 reconnect alone while testing character select, spawn selectors or loading screens.
