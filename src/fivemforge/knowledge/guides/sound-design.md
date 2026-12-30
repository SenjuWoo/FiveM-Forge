---
title: Sounds that sound right
summary: Loudness, distance and length for each kind of sound, loops without a click, several takes, and what to ask for when you make sounds from words
group: audio
keywords: sound design, loudness, volume, too loud, too quiet, loop clicks, sound distance, mono or stereo, sound recipe, make a sound, cash register, door sound, alarm sound, lautstärke, klang, volumen
---
Say what one hears, where it is and how far it carries:

```
fivemforge audio make "cash register, drawer opens, short bell" --out sounds/kasse.wav
```

Then make a resource of the folder and place it: `fivemforge guide audio#own-native-sounds`.

## Rules that save a second round

- **One channel** (mono) for everything at a place. Stereo has no place in the world and is for music and menus.
- **Several takes** of what is heard often: three steps, four hits. The same one ten times in a row sounds like a machine.
- **Start at once.** Silence before the sound feels like lag.
- **Loops**: end and beginning at the same loudness and pitch, 4 to 10 seconds long. A click is a jump between the last and the first sample.
- **Quieter than you think.** A sound heard a hundred times a day is annoying at the volume that sounded good once.
- **Not everybody hears it**: what matters for the game (alarm, door locked) also needs something to see.

## Distance and length

| Kind | Heard to | Length |
|---|---|---|
| button, menu | only the player, no place | 0.05 to 0.2 s |
| key in a lock, small switch | 5 m | 0.3 to 1 s |
| cash register, drawer, food | 10 m | 1 s |
| door, lift, machine | 20 m | 1 to 3 s, machine as a loop |
| radio in a shop | 15 to 25 m | loop |
| car alarm, glass, dog | 50 m | 1 to 3 s |
| siren, alarm of a bank | 150 m and more | loop |
| bang, blast | 300 m and more | with a tail of 2 s |

A good start to tune by ear in the game, not a measurement.

## Say it so that it can be made

Four parts: the thing, what happens, the material, the length. "Metal shutter, rolls up, stops with a clank, 3 seconds" gives something; "cool garage sound" does not. Layers help: a safe is a dial that ticks, a bolt that slides and a heavy door; make three and join them with `fivemforge audio edit`.

Two ways to play it: a **sound of the game** comes out of a place, gets quieter behind walls and obeys the player's volume. A sound in a **page** is right for menus and music. Which one when: `fivemforge guide audio`.

Take recordings only from places that allow it, and write down where they came from. Music of others is forbidden by the platform: `fivemforge guide rules-and-listing`.
