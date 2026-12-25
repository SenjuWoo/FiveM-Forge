---
title: Looking up ids, names and flags
summary: Which command answers which question: models, ids, flags, hashes, positions, animations, and how old the answer is
group: start
keywords: data, tables, spawn names, models, ids, flags, hash, joaat, coordinates, atm, props, animations, sounds, blips, controls, bones, search
---
Nothing about the game has to be guessed. Four commands hold the facts; all of them work offline after the first download.

| Question | Command |
|---|---|
| What is there, and in which table? | `fivemforge search "<words>"` |
| The rows of a table | `fivemforge data <table> <words>` |
| A function of the game or of FiveM | `fivemforge native <name or words>` |
| A function, event or export of a framework | `fivemforge api "<job>"` |

`fivemforge data` lists every table. A table answers to several names: `cars`, `vehicle`, `vehicles` are the same one.

## Ask well

- One or two words find more than a sentence: `fivemforge data props bench`, not `a bench for the park`.
- An exact name shows the whole row: `fivemforge data vehicles adder` gives class, seats, dimensions and price fields.
- The line `use` in the answer names the native that takes the value, with its arguments in order.
- `note` says what is special about the table. Read it once.
- `--limit 100` shows that many rows, `--full` every column without cuts. Both together with a large number give a whole table.

## Flags

Numbers that hold several switches are taken apart and put together:

- `fivemforge data handling-flags 440010` names the switches in a value from handling.meta.
- `fivemforge data anim-flags "LOOPING|UPPERBODY"` gives the number for `TaskPlayAnim`.
- With several flag fields of one name, put the field first: `fivemforge data handling-flags strHandlingFlags 0`.

A name that is not in the table is refused with the nearest ones. Handling flags are written in hexadecimal in the file; the tool reads them that way.

## Hashes

`fivemforge data hash adder` gives the signed, unsigned and hexadecimal form. `fivemforge data hash -1216765807` or `0xB779A091` gives the name back when any table knows it.

- The game and saved data use the signed form, web lists mostly the unsigned one. Compare after `joaat()`, not as text.
- No name found means an addon model, a newer game build, or a hash of something else.

## Places

`fivemforge data places atm --near 215 -800 30` lists the game's own cash machines, fuel pumps, benches, bins and vending machines, nearest first. `interiors` has the coordinates and the loader calls of interiors, `entity-sets` their switchable furniture, `zones` the map areas.

Coordinates of a table are where the prop stands. For a point to stand on, look at it in the game once.

## Animations, sounds, effects

- `fivemforge data anims sit chair` finds dictionaries by words; the exact dictionary lists its clips.
- `fivemforge data scenarios smoke` for animations that bring their own props.
- `fivemforge data sounds beep` gives name and set for `PlaySoundFrontend`.
- `fivemforge data particles smoke` gives the asset to load and the effect to start.

Names tell what something is meant to be, not how it looks or sounds. Say so when you choose one unseen.

## How old is this

Each answer names its source, its date and, where known, the game build it was taken from. A model of a newer build exists for players only when `sv_enforceGameBuild` allows it: `fivemforge data builds` lists the builds.

`fivemforge sync` fetches natives, builds and tables again and prints what is new. A version that suddenly lost many rows is refused and the old one stays. `fivemforge sync upstreams` compares the versions the forge itself is built on with their sources; it only reports.
