---
title: Finding a name, a number or a thing of the game
summary: Say it in your own words with find, or ask a table for the exact name; flags, hashes, places, and how old the answer is
group: start
keywords: find, data, tables, spawn names, models, ids, flags, hash, joaat, coordinates, atm, props, animations, sounds, blips, controls, bones, search, which prop, what is it called
---
## Say what you mean

```text
fivemforge find "a big red neon sign"
fivemforge find "sound of a cash register"
fivemforge find "man leaning on a wall"
fivemforge find bench --size 1-2.5
```

Nobody has to know that the game says "till" for a cash register. English, German and Spanish work. The answer has the name to use, the size of a prop, the line of code, and in `next` the command that makes a picture. **Look at the picture before you build with it**: a name says what a thing is meant to be, not how it looks.

- The wrong kind of thing came back? Say which: `--kind props`, `sounds`, `animations`, `people`, `icons`, `colours`, `controls`; `fivemforge capabilities find` lists them all.
- `left_out` names the words that found nothing. Say those another way.

## Which command for which question

| You ask | Command |
|---|---|
| what does this word mean, how is such a thing made | `fivemforge atlas archetype` |
| which prop, sound, animation, person, icon | `fivemforge find "<words>"` |
| all rows of one list, an exact id | `fivemforge data vehicles adder` |
| what a function of the game does | `fivemforge native "open a door"` |
| a call of ESX, QBCore, Qbox or ox_lib | `fivemforge api "give money"` |
| what is this file of the game, where does it lie | `fivemforge vanilla find prop_atm_01` |
| what does my server have | `fivemforge catalog <server> items bread` |

All of it works without the internet after the first download.

## One table

`fivemforge data` lists the tables; each one also answers to its everyday names (`cars`, `vehicle`).

- One or two words find more than a sentence. An exact name shows the whole row.
- `use` in the answer is the native that takes the value, with its arguments in order. `note` says what is special.
- `--limit 100` shows more rows, `--full` every column.

## Flags

Numbers that hold several switches are taken apart and put together:

- `fivemforge data handling-flags 440010` names the switches in a value from handling.meta.
- `fivemforge data anim-flags "LOOPING|UPPERBODY"` gives the number for `TaskPlayAnim`.
- Several fields with the same kind of number: name the field first, `fivemforge data handling-flags strHandlingFlags 0`.

A switch that is not in the table is refused, with the nearest ones. handling.meta writes these numbers in hexadecimal, and the tool reads them that way.

## Hashes

The game turns names into numbers. `fivemforge data hash adder` gives all three ways to write one. `fivemforge data hash -1216765807` or `0xB779A091` gives the name back, when any table knows it.

- The game and saved data use the signed number, lists on the web mostly the unsigned one. Compare after `joaat()`, not as text.
- No name found: an add-on, something newer than the tables, or a hash of something else.

## Places

`fivemforge data places atm --near 215 -800 30` lists cash machines, fuel pumps, benches, bins and vending machines of the game, nearest first. `fivemforge data interiors bank` has positions and the calls that load them, `entity-sets` the furniture that can be switched, `zones` the areas of the map.

The position is that of the prop. For a point to stand on, look at it in the game once.

## How old is this

Each answer names its source, its date and, where known, the game build. A model of a newer build exists for players only when `sv_enforceGameBuild` allows it: `fivemforge data builds`.

`fivemforge sync` fetches natives, builds and tables again and prints what is new. A version that suddenly lost many rows is refused and the old one stays.
