---
title: Liveries and emergency lights
summary: Police, ambulance, taxi and company cars: paint a livery on a template, flashing lights with patterns, extras, and the scripts that switch them
group: vehicles
keywords: livery, skin, wrap, decal, police car, ambulance, fire truck, siren, els, lightbar, emergency lights, flash pattern, sirenSettings, carcols, SetVehicleLivery, wigwag, strobe, template
runs: yes
---
```bash
fivemforge vehicle new cop --class emergency --like police3       # no model yet: the forge's own car, with a light bar that works
fivemforge vehicle livery resources/cop --template sheet.png      # the sheet to paint on
fivemforge vehicle livery resources/cop police.png sheriff.png --picture cop.png
fivemforge vehicle siren resources/cop --pattern triple --colors red,blue
```

Both change the resource in place, read the result back and work on any car in the resource (`--car` picks one of several). Keep a copy of a pack that is not yours.

## Paint a livery

1. `--template` draws the unfolded body. On a car whose paint has no livery layer the forge adds one: driver side, passenger side, top, front and rear, each upright, so text reads the right way on both sides.
2. Paint on a layer above it in any program, or generate the picture. Leave the lines of the template out of the final image.
3. Transparent pixels show the car's own paint colour. A full picture hides it.
4. Save as `.png`, square, 2048 or 1024. The game shows 1024 with default settings.
5. Look at `--picture`, one per livery: text not mirrored, nothing cut at the doors. On the open bonnet, seen from behind, text stands on its head; that is right.

A car that already has liveries keeps them; new ones get the next numbers. At most 30.

All liveries of a car are in memory together, 0.7 MB each at 1024, twice that with transparency. A fleet with ten liveries is better split into a tuning kit, where only the chosen one loads: `VMT_LIVERY_MOD` in `fivemforge guide vehicle-metas#tuning-parts`.

## Switch liveries

```lua
-- client, for the vehicle this player controls
SetVehicleLivery(vehicle, 1)         -- the second one; counting starts at 0
local count = GetVehicleLiveryCount(vehicle)
```

The game sends the choice of the owner to the others. A livery from a tuning kit is a mod instead: `SetVehicleModKit(vehicle, 0)`, `SetVehicleMod(vehicle, 48, index, false)`.

Colours under a transparent livery matter: set them with `SetVehicleColours(vehicle, primary, secondary)`.

## Emergency lights

The car needs lamps: bones `siren1` to `siren20`. In your own mesh name the lamp objects `siren1`, `siren2` and so on, left to right, and what holds them `lightbar`; a finished model gets them with `fivemforge vehicle edit <resource> --bone siren1@-0.4,0.1,top`, one for each lamp. Such a point throws light on the road and on walls; what glows itself is a mesh.

| `--pattern` | Looks like |
|---|---|
| `alternate` | left, right, left, right |
| `double`, `triple` | two or three flashes per side, the usual LED bar |
| `strobe` | very fast |
| `slow` | long left, long right |
| `sweep` | a light runs over the bar and back |
| `rotate` | turning beacons |
| `steady` | always on while the siren is on |

`--colors amber` for all lamps, `red,blue` for left and right, `red,white,blue` for left, middle and right; hex works too. `--bpm` is the speed: 32 steps are one round, 600 is 3.2 seconds, the game's own police cars use 220. `--no-headlights` leaves the headlights out.

The answer draws each lamp over one round:

```
siren1  #.#.....#.#.....  red
siren4  ....#.#.....#.#.  blue
```

E switches the lights. The car also needs `FLAG_EMERGENCY_SERVICE` or `FLAG_LAW_ENFORCEMENT` in vehicles.meta; the command sets it. The sound comes from the engine sound: `--like police3` in `vehicle new`, or a `police` name in `audioNameHash`; own tones: [Siren sound](#siren-sound).

Each setting has an id from 1 to 254 (one byte; a patch for more is open and not merged, citizenfx pull request 4322, seen on 2026-12-25), shared by the whole server and the game, which has 1 to 20 itself. A clash changes the lights of other cars: `fivemforge vehicle ids resources --apply`. With more than about 200 different settings let similar cars share one.

## Siren sound

```
fivemforge audio siren resources/patrol slow.wav fast.wav horn.wav
```

| File | Tone |
|---|---|
| `slow.wav` (also `wail`) | the long one, siren key |
| `fast.wav` (also `yelp`) | while the horn is held |
| `warning.wav` (also `hilo`, `phaser`) | the second tone of some cars |
| `horn.wav`, `blip.wav` | horn; a short tap |

Each file is **one round** of the tone: a wail once up and down, a yelp once. The forge closes it to a loop, levels it, and leaves every tone you did not give to the game. It makes a siren set and car settings copied from the sound the car has now, and changes `audioNameHash` in `vehicles.meta` to them: engine, doors and gearbox stay. `--car` chooses the car of a resource with several, `--like police3` gives the engine when the car has a sound of another resource.

- One `audioNameHash` holds engine and siren. A car with an own engine sound cannot get an own siren as well.
- The bank is kept loaded near such a car by a small client script. Siren scripts use the tones by name: `PlaySoundFromEntity(id, 'slow', vehicle, 'patrol_siren_set', false, 0)`.
- Delete every such car, then `ensure`; players reconnect.
- Which key plays which tone is the game's rule for its own police cars and only shows in the game.

## Lights by script

Lightbars that switch on in steps, arrows, alley lights: use extras. Each lamp state is an extra of the model, and a script shows and hides them.

```lua
SetVehicleExtra(vehicle, 1, false)   -- false shows it
SetVehicleHasMutedSirens(vehicle, true)
SetVehicleSiren(vehicle, true)       -- lights without the sound
```

Scripts of this kind (ELS and its relatives) need their own configuration per car and models built for them. Such a car without the script has dead lamps: give it a siren setting as above.
