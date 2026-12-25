# {{title}}

An interior built from the description in `interior.json`.

## Build

1. Open `interior.json`. `at` is the world position of the corner [0, 0] of the plan at floor height, `heading` turns the building.
2. `fivemforge map mlo interior.json --out .` writes the models, textures, collision, ytyp and ymap into `stream/` and the positions of the doors into `shared/interior.lua`.
3. Build again after every change. Files in `client/` and `server/` are yours, the build leaves them alone.

A changed interior shows up after a reconnect of the client, not after a restart of the resource.

## In the game

`/{{ident}} in`, `/{{ident}} out`, `/{{ident}} door 3 lock`, `/{{ident}} set christmas on`. In `server.cfg`:

```cfg
ensure {{name}}
add_ace group.admin command.{{ident}} allow
```

## For other scripts (server)

```lua
exports['{{name}}']:setDoorLocked(3, false) -- the number is the one in shared/interior.lua
exports['{{name}}']:setEntitySet('christmas', true)
exports['{{name}}']:isDoorLocked(3)
```

Check the player's rights before you call them; the exports trust the server.

## Doors by job, item or code

The locks of these doors are here. A door script (`ox_doorlock`, `fivemforge recipe doorlock`) that registers the same doors a second time fights with this one. Either keep them here and let your job or item check call `setDoorLocked`, or empty `doors` in `shared/interior.lua` after each build and give the door script the models and coordinates that stood there.

## Without a doorway to the street

An interior below ground has no portal to the outside. `"entrance": [x, y, z, heading]` in `interior.json` is the place in the world where players press E to get in, `"inside": [x, y]` the spot of the plan where they arrive and press E to get out. The server checks both distances.
