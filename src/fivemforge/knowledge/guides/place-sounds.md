---
title: Sounds of places and rooms
summary: Birds in a park, waves, a humming fridge, a radio in a shop, a club with a DJ; echo in interiors, sound that stops at closed doors, and sounds of the game as files
group: audio
keywords: ambient, ambience, ambient zone, AmbientZone, AmbientRule, emitter, static emitter, SetStaticEmitterEnabled, LinkStaticEmitterToEntity, SetEmitterRadioStation, reverb, echo, InteriorSettings, InteriorRoom, occlusion, ymt, naOcclusionInteriorMetadata, room tone, mlo sound, boombox, speaker, dj, club, extract, awc to wav
runs: no
---
## Choose

| You want | Way |
|---|---|
| birds, wind, waves, distant traffic in an area | `fivemforge audio zone`: the game plays them by itself, no script starts them |
| a fridge, a machine, a neon sign at one point | `fivemforge audio emitter` |
| a sound when something happens: door, alarm, till | `fivemforge audio sounds`, played by a script (`guide audio`) |
| a station of the radio wheel in a shop, a club, from a music box | `fivemforge new speakers <name>` |
| music from a link or a file at a place | `fivemforge new radio <name>` |
| an interior that echoes and whose walls hold sound back | `fivemforge audio room <interior>` |
| voices of players with echo | the same `audio room`, with `voice_useNativeAudio` (`guide voice`): by the README of pma-voice voices then go through the sound of the game |

## Areas and points

```
fivemforge audio make wind crickets --out wav
fivemforge audio zone resources/park wav/wind_loop.wav --name wind --at 1100.5,-640.2,57.0 --size 120,90,30
fivemforge audio zone resources/park gull_1.wav gull_2.wav --name gulls --at 1100.5,-640.2,57.0 --size 120,90,30 --every 15-40 --hours 6-20
fivemforge audio emitter resources/park fridge_loop.wav --at 1098.0,-650.1,57.4 --distance 8
fivemforge audio zone resources/park            # what it has
fivemforge audio zone resources/park --name gulls --remove
```

- `x_loop.wav` never stops. A file without `_loop` is played now and then, `--every 15-40` seconds, in a zone somewhere around the listener. `gull_1.wav`, `gull_2.wav` are takes of one sound.
- `--at` is the middle, `--size` length, width and height in metres, `--turn` a heading. Coordinates can be pasted as `vector3(...)`.
- `--hours 21-5` is the night on the clock of the game.
- The same `--name` replaces a place. Several places share one resource; the resource is made when it does not exist.
- A background belongs behind everything else: loops of a zone are made quiet (-26 LUFS), other sounds -20. `--loudness` changes it.

How it hangs together: an `AmbientZoneList` called `ambient_zone_list` names the `AmbientZone`s; a zone is a box and names `AmbientRule`s; a rule says when, how often and where its sound plays; the sound lies in a `.dat54.rel`, its samples in an `.awc`. The game does not load banks of a resource for a zone, so a small client script keeps each one loaded near its place. `fivemforge audio check` follows all of it.

## Rooms

```
fivemforge audio room resources/my_bar
fivemforge audio room resources/my_bar --set hall=hall,store=dry
fivemforge audio room resources/my_bar --like shop
```

Two things are made. Both need the interior as a resource with its `.ytyp` and `.ymap`; an encrypted one only its maker can do.

**Echo.** `InteriorSettings` with the name of the interior, and one `InteriorRoom` for each room with how much of a small, medium and large room is heard. Without `--like` the forge takes the kind from words in the name (bar, wc, garage, hall) and from the size.

| Kind | Small, medium, large | For |
|---|---|---|
| `dry` | 0.1, 0, 0 | carpet, curtains, a studio, a bedroom |
| `room` | 0.3, 0, 0 | living room, back room, small office |
| `shop` | 0.5, 0, 0 | shop, kitchen, bathroom: small and hard |
| `office` | 0.2, 0.35, 0 | lobby, bar, large office, corridor |
| `garage` | 0, 0.4, 0.1 | garage, workshop, stairs |
| `hall` | 0.05, 0.3, 0.2 | warehouse, church, club, hangar |

The numbers are the usual ones of the 2,075 rooms the game has itself.

**Walls and doors.** `stream/<number>.ymt` lists every doorway and every way through them, so that a shot in the next room is dull behind a closed door. Models with `door`, `gate`, `glass` or `window` in their name count as such in a doorway. The number is made from the name of the interior and its place to the centimetre: **after you moved the interior, run the command again**. `check` reports a file that fits no interior (`AUDIO-OCCLUSION`).

A room without a doorway in the `.ytyp` cannot be heard from anywhere: portals first, `guide mlo`.

## A radio at a place

```
fivemforge new speakers shop_radio --set place=shop --set station=RADIO_02_POP --set "at=25.7, -1347.3, 29.5"
fivemforge new speakers club --set place=club --set "at=-1387.0, -618.0, 30.8"
fivemforge new speakers musicbox --set place=box
```

`club` has a desk where people with the right (`ace`) change the station. `box` gives players `/musicbox` to put one down and pick it up, `/musicbox next` for the next station. From any other server script:

```lua
-- server
local id = exports.shop_radio:play('RADIO_02_POP', vector3(25.7, -1347.3, 29.5), 'prop_boombox_01')
exports.shop_radio:tune(id, 'RADIO_01_CLASS_ROCK') -- or 'OFF'
exports.shop_radio:stop(id)
```

It works with stations of the game (`fivemforge data radio-stations`) and with your own (`guide radio-stations`): that is the way to own music with the game's distance, walls and volume. The game has **one** emitter that scripts may place, `SE_Script_Placed_Prop_Emitter_Boombox`, heard about 50 metres. The template puts it at the nearest speaker of each player; two speakers close together therefore do not sound at once.

`fivemforge audio play <sound, station, file or resource>` prints the lines a script needs for any of them.

## Out of the game

```
fivemforge data sounds checkpoint
fivemforge audio extract CHECKPOINT_PERFECT HUD_MINI_GAME_SOUNDSET --out wav
fivemforge audio extract ptl_pistol --out wav           # a bank by its name
fivemforge audio extract resources/shop_sounds --out wav
```

The first form follows a sound of a script to its samples in your own copy of the game. The game often mixes several samples and bends their pitch while it plays; you get the samples. It needs `fivemforge vanilla index` once.

## Silent

| You see | Reason |
|---|---|
| a new zone is silent for everybody | game settings are read when the client loads: restart the game once |
| only a zone, or a part of it, is silent | `fivemforge audio check <resource>` names the missing link |
| silent outside, right inside | `--size` is the box; its height counts too |
| echo, but walls let everything through | the number of the `.ymt` does not fit: the interior was moved |
| right on GTA V Legacy, silent on Enhanced | reported there: sound banks of resources do not load. A page plays on both: `new radio` |
| a speaker stops when another one is closer | one emitter for scripts, see above |

What only the game shows: whether the loudness fits, and how a room feels. Stand in the middle, then at the edge, then behind a closed door.
