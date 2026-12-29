---
title: Templates and recipes for scripts
summary: Which template or recipe fits a request, how to put one into a resource, how to combine and change them
group: code
keywords: recipe, template, snippet, example, job script, shop, robbery, drugs, garage, delivery, mission, crafting, door lock, admin commands, whitelist, discord log, spawn vehicle, blips, new script
---
Four ways to start, best first:

1. **`add`** when the server already has a resource for it. A job, item, shop, stash or dealer car is an entry in existing files, not a script: `fivemforge add job tuner --server <server> ...`.
2. **`new script <name> --with fishing,skills,dealer`** puts finished features together in one script, wired to each other and tested: `fivemforge guide modules`. `add <module> <resource>` puts one more in.
3. **`new <template> <name>`** makes a complete resource with config, locales, README and tests.
4. **`recipe <name> --into <resource>`** puts one tested building block into a resource you have.

`fivemforge new` and `fivemforge recipe` list everything, with options.

## Which one

| Request | Start |
|---|---|
| anything new with points on the map and a server action | `new script` |
| job with duty, ranks, boss menu, work at places | `new job` |
| shop with your own rules (a plain one: `add shop`) | `new shop` |
| gathering, crafting, processing | `new crafting` |
| car dealer with camera, test drive, garage and keys | `new vehicle-shop` |
| store or house robbery with police and cooldown | `new robbery` |
| selling drugs to people on the street | `new drugs` |
| garage: list, take out, put away, keys | `new garage` |
| delivery, garbage: a loop of stops | `new delivery` |
| taxi with people who get in and out | `add taxi` |
| an app in the phone of the server | `add phone-app` |
| guards, a target, a way back in time | `new mission` |
| page, tablet, inventory, wheel, lock, map, HUD, loading screen | `new page --kind <kind> --look <look>`, `new hud`, `new loading-screen` |
| phone app, phone game, arcade machine | `new phone-app`, `new phone-game`, `new arcade-game` |
| TypeScript or C# | `new typescript`, `new csharp` |
| radio with channels per job, calls, muting | `new radio-voice` |
| `/goto`, `/bring`, `/dv`, `/announce` | `recipe admin-commands` |
| allowlist, password or a check of your own at the door | `recipe connect-gate`; whitelist, bans and queue as a finished resource: `new connection` |
| Discord log, roles as permissions | `recipe discord-log`, `recipe discord-roles` |
| who did what and how much, searchable, in the database | `recipe logger-database` |
| lock doors by job | `recipe doorlock` |
| something at fixed times | `recipe scheduler` |
| car made by the server, with keys | `recipe spawn-vehicle` |
| drift, race or tuning mode for a car that drives | `recipe handling-mode` |
| shops and benches of ox_inventory or qb-inventory, safer | `recipe inventory-guard` |
| own copy of the world: apartment, race | `recipe instance` |
| no weapons in an area | `recipe safezone` |
| blips and markers from a list | `recipe places` |
| lockpick, hacking | `recipe minigame` |
| alert for officers | `recipe dispatch-alert` |
| what happens when an item is used | `recipe usable-item` |
| hunger, cash and job for a HUD | `recipe hud-data` |
| hours played | `recipe playtime` |
| limits on what the server spawns for players | `recipe spawner` |
| who creates which entity, as a log before you block | `recipe entity-watch` |
| teleport, speed, health and weapon that cannot be | `recipe sanity-checks` |
| tell an anticheat about your own teleport or heal | `recipe exempt` |
| tables that change with an update | `recipe migrations` |

## Framework

Templates take `--set framework=...`:

| Value | Result |
|---|---|
| `auto` | finds qbx_core, ox_core, es_extended or qb-core at start. For a script you give away |
| `esx`, `qbcore`, `qbox`, `ox` | only the code for that one. For your own server: shorter, easier to read |
| `standalone` | no framework, where the template offers it |

All calls to the framework are in `server/framework/`. A server with a renamed or private framework needs a change in that file only: `fivemforge guide frameworks`.

## Put a recipe into a resource

```
fivemforge recipe doorlock                                  what it does, options, code
fivemforge recipe doorlock --into resources/[local]/police  writes the files and the manifest lines
fivemforge test resources/[local]/police                    its test runs inside your resource
```

- The answer names the call that connects it with your code (`use`), steps outside the resource (`setup`) and traps (`watch`).
- It never overwrites a file you have. `--force` does.
- The framework is taken from your resource. `--set framework=esx` chooses another.

## Change one to fit

1. Read `config/` first: most wishes are a value there.
2. Write the new rule as a test, then change the code: `fivemforge guide testing`.
3. Keep the order in handlers: check the sender and the values, take the lock, take money or items, do the work, give it back when the work fails.
4. A new place that is used with a key goes through `World.action`, a new text into every file of `locales/`.
5. `fivemforge check` and `fivemforge test` after each step.

## Two in one resource

Modules (`fivemforge guide modules`) are made for it: `fivemforge add delivery <resource>` puts the round of parcels into a job made with `new job`. Two templates are not: each is a whole resource. Make the one that is closest and add modules to it, or keep them as two resources.
