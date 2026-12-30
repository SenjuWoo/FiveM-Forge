---
title: Start here: words, and how something you downloaded gets onto a server
summary: Client, server and resource in plain words, the way of a downloaded script, car or map onto a server, what to leave alone, and the first own thing
group: start
keywords: beginner, new here, first steps, what is a resource, noob, install a script, install a car, install a map, downloaded, how do i add, where do i put, put on my server, ensure, start a resource, no coding, anfang, instalar
---
Say what you want in your own words, in quotes: `fivemforge plan "a shop where players buy bread"`. The answer lists the commands in order. Look up a word you do not know: `fivemforge atlas ytyp`.

## Five words

| Word | Means |
|---|---|
| server | one program somewhere that knows the truth: who has how much money, who owns which car |
| client | the game on the PC of one player: draws, plays sounds, reads keys. Whoever sits there can change it, so it only asks and never decides |
| resource | a folder with a file `fxmanifest.lua`. Everything comes in this unit: a script, a car, a map |
| `server.cfg` | the list of what the server starts, from top to bottom |
| framework | the resource that knows characters, money and jobs: ESX, QBCore or Qbox. Scripts are written for one of them |

## Put a downloaded resource on your server

1. Unpack it somewhere else first, not in the server. Look for `fxmanifest.lua`: the folder that holds it is the resource, folders above it are only packaging. No such file anywhere: it is a mod for the single player game, see below.
2. Look what is inside: `fivemforge audit <folder>` looks for hidden loaders and back doors, `fivemforge check <folder>` for what will not work. Its README says what it needs.
3. Copy the resource folder into `resources/[local]` of the server. Square brackets make a drawer: everything in it is found. A short name in small letters without spaces; some scripts insist on their own name.
4. A `.sql` file goes into the database once: `fivemforge db check <file>`, then `fivemforge db import <server> <file>`.
5. Add `ensure <name>` at the end of `server.cfg`. Order counts: database, libraries, framework, then everything that uses them.
6. Settings are in `config.lua`. Items the script needs go into the inventory: `fivemforge add item bread --server <server>`.
7. Start the server and read the first red line of the console: `fivemforge explain "<the line>"`.

## A mod for the single player game

Files such as `dlc.rpf`, `.yft` or `.ymap` without a manifest have to become a resource:

| You have | Do |
|---|---|
| a car (`.yft`, `.ytd`, `vehicles.meta` or a `dlc.rpf`) | `fivemforge vehicle new <name> <folder>` |
| a map (`.ymap`, `.ytyp`, `.ydr`, `.ybn`) | `fivemforge guide streaming` |
| clothes (`.ydd`, `.ytd`) | `fivemforge guide clothing` |
| a script for ScriptHook (`.asi`, `.dll`) | it does not run on FiveM: `fivemforge plan "<what it does>"` |

Never put mods for `gta5.exe`, trainers or an `update.rpf` into a server.

## Leave alone

- Packs that offer paid scripts for free: the usual way a back door gets in. Protected scripts only work for the account that bought them.
- Files of a resource with `.fxap` are protected: its settings can be changed, the rest cannot.
- Two resources for the same job: two inventories, two frameworks, two HUDs.
- Several new things at once. One, then start, then the next: else nobody knows which one broke it.

## Your first own thing

```
fivemforge new script my_first
fivemforge check my_first
fivemforge test my_first
```

`fivemforge new` without a name lists what else it can make: shops, jobs, maps, cars, pages. Change one value in `config.lua`, type `restart my_first` in the server console, look what is different. No server yet: `fivemforge guide server`.
