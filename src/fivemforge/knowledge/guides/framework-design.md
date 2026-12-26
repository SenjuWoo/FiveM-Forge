---
title: A framework of your own
summary: What `new framework` gives you, how to extend it, and the rules behind login, money, saving, vehicles and the public API
group: frameworks
keywords: own framework, custom framework, framework from scratch, core, roleplay base, gamemode, character system, ledger, session, save, migrations, public api, dupe, ox_inventory bridge
---
```
fivemforge server create <server> --framework own            a new server: core, ox_inventory with its bridge, server.cfg, database settings
fivemforge new framework mycore --in <server>/resources      the core alone, into a server you have
fivemforge test "<server>/resources/[mycore]"
```

Take an existing framework when you want to use ready-made scripts: jobs, phones and housing for ESX, QBCore and Qbox do not run on your core until each is moved to it. Take your own when the game mode is different, or when you write everything yourself.

The template is a working core, not a skeleton: `mycore` and an example job, `mycore_miner`, that uses only the public API. Its `README.md` has the lines for server.cfg and the whole API.

| File | Holds |
|---|---|
| `server/connect.lua` | checks before a player gets in: database ready, licence, no second session |
| `server/session.lua` | one state per player: choosing, loading, playing, leaving |
| `server/characters.lua` | list, create, delete, load, save |
| `server/money.lua` | accounts, ledger, transfer |
| `server/groups.lua` | jobs and gangs with grades, duty, permissions, ACE principals |
| `server/statuses.lua`, `server/vehicles.lua` | hunger and thirst; owned vehicles |
| `server/api.lua`, `lib/init.lua` | the only way in for other resources |
| `server/migrations.lua`, `migrations/` | tables, and every later change to them |
| `config/` | slots, start money, spawn points, groups |
| `client/`, `web/` | character selection, spawn, death |
| `ox_inventory/` | bridge for ox_inventory: `fivemforge server add <server> ox_inventory` puts it in its place, also after an update of ox_inventory |

## Extending it

- A feature is a resource of its own next to the core, like `mycore_miner`. It calls the API and listens to events; it never reads the core's tables.
- Whitelist, bans and a queue: `fivemforge new connection <name>`, beside the core. `new characters` is not for this server: the core has its own selection.
- Scripts for it: `fivemforge new shop <name> --set framework=own --set core=mycore`; the same with `script`, `ui`, `job`, `delivery`, `crafting`, `robbery`, `mission`, `drugs`, `outfits`, `radio-voice`. For a script you have: `fivemforge recipe framework-layer --set framework=own --set core=mycore --in <resource>`.
- A script for ESX, QBCore or Qbox: `fivemforge port <resource> --to own --core mycore`; `by_hand` lists what it leaves to you.
- A new field of a character: `setMetadata(src, key, value)`. A new table: `fivemforge migrate new <core> <what>`.
- A new job: an entry in `config/groups.lua`, or `registerGroup` from the job's resource.
- A new account: a name in `Config.StartMoney` in `config/server.lua`. Characters that exist already get it empty at their next login.
- A rule from outside, such as a ban list or a whitelist: `lib.registerHook('mycore:connecting', function(payload) return false end)`.
- After each change: `fivemforge check` and `fivemforge test` on the folder `[mycore]`. Its tests contain 100 transfers at once with an unchanged sum, a drop during load and save, a double select, a relog within a second and a database that is away.

## The rules behind it

**Session.** A player is in exactly one state, and only the server changes it. Each request names the state it needs; anything else is refused. A lock per character makes load, save and transfer wait for each other, so a quick reconnect cannot load data that the old session is still writing. After every `await`, confirm the same character is still loaded on `source`.

**Inventories & exchanges.** Expose atomic `Exchange(src, take, give)` and `CanExchange` (counting slots freed by taken items) instead of take-then-give-then-refund. Fetch database ids (serial, phone number, bag id) before choosing a slot and writing without yielding; check both sides before swapping; never silently drop overflow money.

**Accounts of players.** Characters belong to an account number of the core. `license2`, `license` and `fivem` lead to it, because the licence of some players changes since June 2026. Discord and Steam do not: two people can share them. `/linkuser` joins two accounts by hand.

**Character ids.** The database number stays on the server side of the core. Players see a random public id, because consecutive numbers tell strangers how many characters exist and invite guessing.

**Money.** The database decides, memory follows. `UPDATE ... WHERE balance >= ?` with one row changed, both sides and the ledger row in one transaction. Every change has a reason and the name of the resource. A `requestId` makes a repeated payment harmless. Amounts are whole numbers from 1 up to a limit; NaN, fractions and text are refused.

**Saving.** Money, groups and vehicles are written at once. Position, statuses and metadata are saved every few minutes when they changed, at logout, one minute before a planned restart of txAdmin, and when the resource stops. A failed save is kept and repeated.

**Vehicles.** An owned vehicle is in the world once at most. The core notes it before the first wait, so five requests at once spawn one car. A car that disappears, or a restart, puts it back into its garage.

**Public API.** Exports with the server id first and plain values back. No player object that leaves the core: functions in it would become remote references, and a copy grows old. Wrong types raise an error with the name of the calling resource; a refusal answers `false, reason`.

**State bags.** Name, job and public metadata only, written by the server. `setr sv_stateBagStrictMode true` keeps clients from writing them. Health, money and permissions never live in one.

**Restart.** `restart mycore` with players online continues where they were: the active character stands in the table `mycore_users`, and other resources get `characterLoaded` again.

## Before players come

1. Set the first spawn, start money and statuses in `config/server.lua`, slots, names and hospitals in `config/shared.lua`, jobs in `config/groups.lua`.
2. `fivemforge db check` on every new migration, then import nothing by hand: the core does it at the start.
3. Remove other resources that spawn players or load characters.
4. Try it with two real clients: login, both characters, relog, restart of the core, death. The simulator cannot show feel, streaming or the spawn itself.
