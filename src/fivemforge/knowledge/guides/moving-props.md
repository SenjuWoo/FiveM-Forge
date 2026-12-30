---
title: Props that move
summary: Fans, lids, drawers, machines and running pictures - which command, how it works in the game, what goes wrong
group: assets
keywords: animated prop, moving prop, spin, rotate, fan, windmill, lid, chest, drawer, door, machine, ycd, clipDictionary, PlayEntityAnim, uv animation, scroll, animated texture, screen, neon, conveyor belt, flipbook, sprite sheet
---
`fivemforge prop` turns a model file into a prop that moves: model with bones, clip, `.ytyp`, manifest and a command to see it in the game. The clip is read back frame by frame and drawn as eight moments. Loading in the game was not tested by the forge.

| It should | Command | Starts |
|---|---|---|
| turn for ever: fan, sign, windmill | `prop spin fan.glb --part blades --rpm 90` | by itself |
| open and close: lid, hatch, drawer | `prop open chest.glb --part lid --angle 100`, `--slide 0,-0.35,0` | by a script |
| do what it does in Blender | `prop animate machine.glb` | by itself |
| show a picture that runs: water, belt, ticker | `prop scroll belt.glb --part rubber --speed 0.4,0` | by itself |
| show pictures one after the other: screen, blinking neon | `prop film sign.glb --part screen --sheet 4x2 --fps 8` | by itself |

Add `--out <resource folder>`. Without `--part` the answer names the parts of the file.

## The model

- The part that moves has to be an object of its own, or have a material of its own.
- `spin` turns around the middle of the part, along its shortest side: the axle of a wheel. `--axis z` for another one, a negative `--rpm` for the other way.
- `open` hangs a lid on its lower back edge and a door on its left edge. `--hinge right`, `--hinge front-bottom`; a negative `--angle` opens the other way. A lid always goes up.
- `animate` takes moving, turning and changing size of whole objects, and bones that carry stiff parts. A skin that bends does not work on a prop: every face follows one bone.

## Pictures that run

- `scroll`: pictures a second to the right and up. The texture has to repeat, and its coordinates may run over the edge.
- `film`: all pictures lie in one texture, from the top left, row by row. The surface shows one whole picture at a time, so give it coordinates from 0 to 1. A blinking sign is two pictures side by side: on and off.
- A material that glows keeps glowing; the shining layer runs along.
- The shaders that can run have no gloss map; it is left out, and the answer says so.

## In a script

What starts by itself starts for every player, but not in step with others. What opens is played on the entity:

```lua
local dict = 'chest'
RequestAnimDict(dict)
local stop = GetGameTimer() + 5000
while not HasAnimDictLoaded(dict) and GetGameTimer() < stop do Wait(0) end
if HasAnimDictLoaded(dict) then
    PlayEntityAnim(chest, 'open', dict, 1000.0, false, true, false, 0.0, 0) -- stays open; 'close' brings it back
end
```

`PlayEntityAnim` is only seen by the client that calls it. Let the server own the state, for example a state bag on the entity, and play the clip on every client when it changes: `fivemforge guide state-bags`.

## What goes wrong

- Players walk through the lid: the collision of a model stands still, so a moving part has none. A door that has to stop people is a door of the game: `fivemforge guide interiors#doors`.
- It stands still in the game: the `.ycd`, the `.ytyp` and the model belong together. Restart the resource and reconnect, a type in use is kept.
- It moves but far from its place: the origin of the part in Blender does not matter, the hinge does. Set `--hinge`.
- It vanishes when it opens: only for files made elsewhere, whose box holds the closed model alone. The forge makes the box large enough for the whole way.
