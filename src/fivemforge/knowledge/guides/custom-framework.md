---
title: A framework nobody documented
summary: Learn a custom framework in the order that works: survey, core, player and money, tables, one resource from start to end, then a map for the next one
group: server
keywords: custom framework, own framework, unknown framework, private framework, friend's server, undocumented, understand this server, codebase, core object, import file, getcoreobject, provide qb-core, player object, snapshot, copy, live object, project map, onboarding
---
A custom framework looks like a known one until it does not: `GetPlayer` answers, but with a copy; `RemoveMoney` exists, but returns nothing when it fails. So read before you write, in this order. Half of what you need, one command prints.

1. **The owner's rules.** `AGENTS.md`, `CLAUDE.md`, `README` and `docs/` in the server folder: names, languages, folders nobody touches. Work on a copy: `fivemforge guide existing-server`.
2. **`fivemforge survey <server>`**: the core and the ways to it, where settings live, tables, routing buckets, clashes.
3. **`fivemforge survey <server> --map <server>/MAP.md`**: all of it in one file, with open questions at the end. You answer them during the next steps.
4. **The core.** Read the import file, then the function behind the export. Below.
5. **Player and money.** Read the functions that change money, items and jobs from the first line to the last. Below.
6. **Tables.** `fivemforge survey <server> --table <name>` for the player table and each one you will touch: columns, who writes, who reads.
7. **One resource from start to end.** A small one that is used every day, a shop or a job: manifest, client, event, server, core, table, and the way back. It shows how this author does things. `fivemforge survey <server> --resource <name>` and `fivemforge surface <resource>` go beside it.
8. **Run it.** `fivemforge boot <server or resource>` says what loads and what nobody triggered. A setup file brings simulated players past the character screen: `fivemforge guide testing-hard-cases#a-boot-that-gets-past-the-character-screen`.
9. **Write down what you learned** under `## Notes` in the map: file and line, no guesses. The next run of `--map` keeps it. Name the map in the `AGENTS.md` of the project, or nobody opens it.

## The ways to a core

`survey` lists those it finds under `core.ways_in`, with the number of resources that use each. Take the one most resources take.

| Way | Looks like | Take care |
|---|---|---|
| import file | `shared_script '@core/shared/import.lua'` in the manifest, then a global | the file runs again in every resource: tables in it are not shared between them |
| core object by export | `exports.core:GetCoreObject()` | what comes back is a copy; functions in it run in the core, tables in it do not change later |
| single exports | `exports.core:Notify(...)` | one call across the border each time: not in a loop per frame |
| event | `TriggerEvent('core:getObject', function(obj) ... end)` | an old way; works only after the core has started |
| another name | `provide 'qb-core'` in the manifest of the core | scripts for the other framework start, but only what the author rebuilt is there. Compare each function they call with the core. With `ox_lib` 3.43+, `provide 'qb-core'` also turns on `ox_lib`'s user/ban system (`ox.db`, join gate, `players` changes); `ox_enableUserSystem false` does not stop it — stay on `3.42.2` or test joins on a copy first |

A resource that needs the core names it: `dependency 'core'`. Without that line the start order decides whether the export exists.

## Is the player object live or a copy?

Everything that crosses an export or an event is copied. Three forms are common, and `survey` names the one it sees under `player_object`:

- **A copy.** `player.money.cash` is the amount at the moment of the call. Get the player again after every `Wait`, callback, query and payment.
- **A copy with methods.** The import file puts `setmetatable` around the data, and `player.removeMoney(50)` calls an export. The money changes, `player.money.cash` still shows the old amount.
- **Live.** Only inside the core, where the table itself lives.

The mistake that follows is always the same: compare with the copy, wait, pay. Let the function that pays decide, and look at what it returns.

## Questions for the functions that matter

Answer them from the code, for "add money", "remove money", "give item", "remove item" and "set job":

- What does it return when it fails: false, nil, nothing? `if not removeMoney(...)` is wrong when success returns nothing too.
- What does it do with NaN, a fraction, a negative number? If nothing stops them there, every caller has to: `fivemforge guide hostile-values`.
- Does it save at once, on a timer, or when the player leaves? A crash loses what lies between.
- Which event does it send afterwards? The hud and the phone listen to it; a change past the function is not seen.
- Can it be called for a player who is offline?

## Settings: file or database

`survey` lists tables that hold settings, files that the server writes itself, and values kept with `SetResourceKvp`. Where a table is read at the start and copied over the config, the file only gives the first values: a change in `config.lua` does nothing on a server that has run once. Look for the line that writes into `Config`, and for the admin menu that writes the table.

Files that the server writes into its own folders are lost when you replace the folder. Copy them back.

## Routing buckets

`survey` shows who puts players into which range and where two ranges meet. For a new one, take a base that is far from all others and write it into the map. Ask `GetPlayerRoutingBucket(src)` before you move somebody and give that number back afterwards: 0 is wrong for a player who was inside a flat.

## Moving scripts to it

```
fivemforge port <resource> --to own --map calls.json
```

The first call writes `calls.json`: one line for each thing the script asks of its framework, filled with the calls of a core made by the forge. Put the calls of this core in their place and run the command again: it writes the converted copy. Keep the file; the next script needs most of the same lines.

- `{src}`, `{account}`, `{n}`, `{item}`, `{player}` stand for what the script passes; `{reason?'script'}` has a default; `<<, {reason}>>` is left out when the script passes none.
- `null` leaves the place as it is and lists it under `by_hand` with file and line. With `null` everywhere you get the list of all framework calls of a script.
- `"event.loaded.server": ["core:playerReady", ["src"]]` is the name of an event and what it passes: `src`, `player`, `data`, `job`.
- What the file does not name goes to ox_lib and ox_inventory.

A core made with `new framework` needs no file: `--to own --core <its resource name>`.

## Your first change

- A resource of its own that uses the core the way its neighbours do. Changes in the core come last, and each one alone.
- Copy the habits, not the holes: check what you read with `fivemforge check <resource>` before you use it as a pattern.
- `check` knows the genuine frameworks. When the core answers under their name, a finding about a function that "does not exist" means: look into this core.
- `fivemforge new script <name>` starts without any framework; put the calls to the core in one file, so that one place changes with it.
- Tests: `fivemforge test <resource>` starts the genuine files of the core with it when they lie in the same server folder.
