---
title: Engine sound of a vehicle
summary: Borrow the sound of a game car, swap it while driving, or build a sound resource from loops; why a car is silent
group: vehicles
keywords: engine sound, audioNameHash, silent car, no engine sound, custom engine sound, v8 sound, ForceUseAudioGameObject, sound pack, dat151, awc, engine swap, electric car sound
---
| You want | Do |
|---|---|
| a fitting sound, no files | borrow one of the game: `audioNameHash` |
| an engine swap in a tuning script | `ForceUseAudioGameObject` |
| a real own sound | a sound resource, one for many cars |

## Borrow

`<audioNameHash>dominator</audioNameHash>` in vehicles.meta: the model name of any game car. It brings engine, horn, doors and, for police cars, the siren. `vehicle new --like` takes the one of the car it starts from.

Choose by engine, not by looks: a V8 muscle car for a V8, `sultan` for a turbo four, `tezeract` or `voltic` for an electric one. `fivemforge data vehicles electric` and the class lists help to find candidates; `fivemforge data vehicles <name>` shows one.

## Swap while driving

```lua
-- client: every player who hears the car has to run it
AddStateBagChangeHandler('engineSound', '', function(bag, _, name)
    local vehicle, stop = GetEntityFromStateBagName(bag), GetGameTimer() + 5000
    while vehicle == 0 and GetGameTimer() < stop do
        Wait(50)
        vehicle = GetEntityFromStateBagName(bag)
    end
    if vehicle ~= 0 and name then ForceUseAudioGameObject(vehicle, name) end
end)
```

The server sets `Entity(vehicle).state:set('engineSound', 'dominator', true)` after it has checked the name against its own list.

## An own sound

```bash
fivemforge audio engine ./v8 --out resources/v8_sound --like dominator
fivemforge audio check resources/v8_sound
```

The folder holds steady loops: `idle.wav`, `low.wav`, `high.wav`, optional `off.wav` (foot off the gas) and `exhaust_*.wav`. Each one is a second or more at one constant speed of the engine, cut so that end and start fit. The game changes the pitch with the revs. `--like` gives doors, horn and gearbox.

Then `<audioNameHash>v8_sound</audioNameHash>`, and `ensure v8_sound` before the cars in server.cfg.

This is the simple form the game uses for trucks and scooters. Sports cars of the game use granular sound, a recorded run through all revs cut into grains; packs that sound like that are made with tools for it. An existing pack works as a resource of its own:

```lua
files { 'audio/*.rel', 'audio/sfx/dlc_viper/*.awc' }
data_file 'AUDIO_GAMEDATA' 'audio/viper_game.dat'       -- the file is viper_game.dat151.rel
data_file 'AUDIO_SOUNDDATA' 'audio/viper_sounds.dat'    -- the file is viper_sounds.dat54.rel
data_file 'AUDIO_WAVEPACK' 'audio/sfx/dlc_viper'        -- the folder
```

`vehicle merge` and `vehicle split` keep the sound files with the cars that use them.

## Silent, or wrong

| What people hear | Cause |
|---|---|
| nothing at all | `audioNameHash` is no known name, or the sound resource starts after the car: `fivemforge vehicle check resources` |
| horn and doors, no engine | the engine entry inside the sound file is broken or its `.awc` is missing: `fivemforge audio check` |
| the driver hears it, others do not | the version for other players (`_npc`) is missing in the pack |
| the first car is silent, later ones not | the sound resource was started too late |
| another pack's sound | two wave pack folders with the same name or the same first 8 letters and the same `.awc` name |

To find out which side is broken, set `audioNameHash` to `sultan`: if the car has sound now, the pack is the problem.

An `.awc` of 2 MB is normal, 3.5 MB is large. One sound resource for ten cars costs a tenth of ten copies.
