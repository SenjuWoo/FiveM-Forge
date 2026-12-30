---
title: What a finished script has
summary: The list a buyer or a careful server owner checks, with the command that proves each point, and the signs of an amateur script
group: code
keywords: quality, checklist, review, professional, paid script, tebex, sell, release, clean code, best practice, readme, finished, polish
---
`fivemforge check <resource>`, `fivemforge test <resource>` and `fivemforge boot <resource> --players 2` answer half of this list. The rest is reading and looking.

## Before you call it done

| Area | Finished means | Proof |
|---|---|---|
| Server decides | clients name a thing, the server knows price, place, right and amount | `surface <resource>`, hostile specs |
| Input | type, whole number, range, distance, rate; one purchase at a time | `fivemforge guide testing#a-hostile-client` |
| Money and items | taken before the work, given back when it fails, result of the framework's call checked | a spec that lets the last step fail |
| Leaving | tables, locks and running work of a player end in `playerDropped` | a spec with `p:drop()` during a query |
| Restart | `ensure` with players online works: they are read again, nothing is left in the world | `sim:restart`, `sim:stop` returns what was left |
| Saving | with the character's id as key, never the player id; also at `txAdmin:events:serverShuttingDown` | a spec that joins again |
| Idle cost | no loop per frame while nobody is near | `boot` shows ticks; `sim:cost` |
| Config | shared and server apart, units in comments, mistakes named at start | `fivemforge guide config-locales` |
| Texts | in `locales/`, English behind every other language | |
| Manifest | version, dependencies, `/onesync` when entities are made on the server | `check` |
| Database | `CREATE TABLE IF NOT EXISTS`, own prefix, index on what is searched, no `DROP` | `check`, a spec with `sim:sql` |
| Commands | behind an ACE, with help and checked arguments | `check` |
| Page | Escape closes it, focus is always given back, waiting, empty and error states, 16:9 to 21:9 | `ui` |
| README | needs, install in five steps, settings, exports and events, known conflicts | read it as a stranger |

## Situations nobody tests

Dead or down, in a vehicle, in water, handcuffed, falling, in another routing bucket, inventory full, item no longer in the config, two players at the same object, target leaves, twice the same key within a tenth of a second, a player with a 40 letter name full of `^1` and `<b>`.

Pick the ones your script can meet and write a spec for each.

## What gives an amateur away

- `Wait(0)` around a distance check; a marker for every shop drawn from anywhere on the map.
- An event that takes a price, an amount or a player id from the client.
- `TriggerClientEvent(..., -1, ...)` for something one player needs.
- `GetPlayerPed(-1)`, `GetDistanceBetweenCoords`, `ESX = nil` with a loop around `getSharedObject`.
- A webhook in a shared config. English texts in the middle of the code. Code of three frameworks in every file.
- No `onResourceStop`: props, peds and frozen players stay after a restart. Blips the game takes away itself.
- A README that says "drag and drop".

`fivemforge check` finds most of these by itself.

## Extras people pay for

- **Extension points**: an event after each important step with its values, an export to ask for the state, a function in the config folder that may refuse. Write them into the README, and keep their names in later versions.
- **Feel**: an animation that fits, a prop in the hand, a progress bar that can be cancelled, a sound, a camera that moves softly. Nobody is teleported while others watch.
- **Admin side**: a command that shows and resets the state of one player.
- **Logs**: money, items and admin actions with player and amount. `fivemforge recipe logger-database` to look things up later, `discord-log` for what staff should see at once.
- **Updates**: a version, a changelog that says what players notice, tables that change by themselves: `fivemforge recipe migrations`.

## Shipping

`fivemforge package <resource>` builds the zip without tests and development files. For a folder with several resources it adds `INSTALL.md`: start order, names, `server.cfg` lines, and the entries and pictures that belong into ox_inventory, qbx_core or qb-core. For encrypted sales: `fivemforge guide escrow`. Say in the notes which frameworks and which edition you tested, and what nobody has seen in the game yet.
