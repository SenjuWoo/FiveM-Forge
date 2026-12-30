---
title: Things in the map that move by themselves
summary: Turning signs, fans, swinging lamps, running screens and flags: with an animation in the model or with a few lines of script, and which one to take
group: maps
keywords: map animation, animated prop, rotating sign, fan, ferris wheel, moving texture, scrolling texture, uv animation, animated texture, neon sign blinking, swinging, conveyor, drehendes schild, ventilator, letrero giratorio
runs: yes
---
| It should | Take |
|---|---|
| turn all the time, somewhere in the map | the script below: one resource, no files |
| run at many places at once, or in every window of a street | an animation in the files |
| only move its texture: water, a ticker, a screen | UV animation, or a page on the screen: `fivemforge guide ui` |
| carry people: lift, wheel, platform | a script with the server as the clock, below |
| blink | a light with a flicker: `fivemforge data light-flashiness` |

## With a script

Only while somebody is near. The angle comes from the network clock, so that everybody sees the same:

```lua
-- client
local MODEL, AT, TURN = `prop_sign_taxi_1`, vec3(895.0, -179.0, 80.0), 36.0   -- degrees in a second
local sign

CreateThread(function()
    while true do
        local near = #(GetEntityCoords(PlayerPedId()) - AT) < 150.0
        if near and not sign and IsModelInCdimage(MODEL) then
            RequestModel(MODEL)
            while not HasModelLoaded(MODEL) do Wait(50) end
            sign = CreateObjectNoOffset(MODEL, AT.x, AT.y, AT.z, false, false, false)
            FreezeEntityPosition(sign, true)
            SetModelAsNoLongerNeeded(MODEL)
        elseif not near and sign then
            DeleteEntity(sign)
            sign = nil
        end
        if sign then SetEntityHeading(sign, (GetNetworkTimeAccurate() / 1000 * TURN) % 360) end
        Wait(sign and 0 or 1000)
    end
end)

AddEventHandler('onResourceStop', function(name)
    if name == GetCurrentResourceName() and sign then DeleteEntity(sign) end
end)
```

Something people stand on: `SetEntityHeading` does not take them along smoothly. Use `SlideObject` or an animated object, and let the server say when it starts.

## In the files

- An animation (`.ycd`) with the name of the model; the archetype in the `.ytyp` names it as `clipDictionary` and has the flags for an animation that starts by itself.
- A moving texture is the same with a UV track: the material moves, the model stands still.
- Sollumz writes both: archetype flags "Has Anim", "Auto Start Anim", and for textures "Has UV anims".
- A wrong flag shows as a prop that stands still; a missing clip with the flag set can crash. Try it alone on a dev server first.

The forge has no command that makes these files; `fivemforge asset info <file.ycd>` shows what is in one. Not tried here in the game.
