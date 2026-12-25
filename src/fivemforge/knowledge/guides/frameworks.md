---
title: Frameworks
summary: Which framework to build on, what each one calls the same thing, when a player is ready, one script for several frameworks, moving a script or a server, characters, owned vehicles
group: frameworks
keywords: framework, esx, qbcore, qbox, qbx, ox_core, nd_core, vrp, standalone, bridge, multi framework, convert, port, multicharacter, character selection, owned vehicle, player loaded, compare
---
Never write a framework call from memory. Ask for it:

```
fivemforge api "how do I take money on qbox"
fivemforge api xPlayer.addMoney
fivemforge api "what replaces QBCore.Functions.GetPlayer on qbox"
fivemforge survey <server>
```

`api` answers from the pinned sources with signature and side; `survey` says what a server runs. Details: `fivemforge guide esx`, `qbcore`, `qbox`, `ox`. `check` reports calls that do not exist, run on the wrong side or belong to another framework.

| | Take it when | State, December 2026 |
|---|---|---|
| Qbox | new roleplay server, or a QBCore server that should move on | active; runs most QBCore scripts through its bridge; ox_inventory |
| ESX Legacy | the server or its scripts are ESX already | active; core rewritten in 1.15, own inventory since 1.16 |
| QBCore | the server is QBCore already | active; player data changed in May 2026, see `guide qbcore` |
| ox_core | you write your own scripts and want clean data | active; few ready-made scripts |
| own core | the game mode is not classic roleplay, or you want full control | `guide framework-design` |
| ND_Core | the server is ND already | one slow maintainer |

vRP runs many large servers, most of them Brazilian, but do not start a new one with it: vRP itself sleeps since 2025, and each fork renamed functions. For a server that runs it: `fivemforge guide vrp`, and `fivemforge new bridge <name> --set vrp=yes`.

One framework per server. ESX stops `qb-core` when it finds it.

## Same thing, different shape

| | ESX | QBCore | Qbox | ox_core | ND_Core |
|---|---|---|---|---|---|
| Call | `xPlayer.f()` | `Player.Functions.F()` | `exports.qbx_core:F(src, ...)` | `player.f()` | `player.f()` |
| Id to store | `identifier` | `citizenid` | `citizenid` | `charId` | `id` |
| Cash | account `money` | `cash` | `cash` | item `money` | `cash` |
| Bank below zero | refused since 1.16, never with ox_inventory | down to -5000 | no limit | refused | no limit |
| Lowest grade | 0 | 0 | 0 | 1 | 1 |
| Grade | `job.grade` number | `job.grade.level` | `job.grade.level` | `getGroup(name)` | `jobInfo.rank` |
| On duty | `job.onDuty` | `job.onduty` | `job.onduty` | active group | no duty |
| Gangs | none | `gang` | `gang`, several | group of type `gang` | group |
| Inventory | own or ox_inventory | qb-inventory | ox_inventory | ox_inventory | ox_inventory |

Always a dot, never a colon, on player objects. Where the bank has no floor, compare the balance before you take money.

## When is the player ready

| | Server | Client | After a restart of your script |
|---|---|---|---|
| ESX | `esx:playerLoaded (src, xPlayer, isNew)` | `esx:playerLoaded`; the ped is there at `esx:onPlayerSpawn` | `ESX.IsPlayerLoaded()` |
| QBCore, Qbox | `QBCore:Server:PlayerLoaded (Player)` | `QBCore:Client:OnPlayerLoaded` | `LocalPlayer.state.isLoggedIn` |
| ox_core | `ox:playerLoaded (src, userId, charId)` | `ox:playerLoaded` | `player.charId` |
| ND_Core | `ND:characterLoaded (character)` | `ND:characterLoaded` | `exports.ND_Core:getPlayer()` |

A script that only listens has no data after `restart <script>`: check the state at the start as well. Clean up at logout too, not only at `playerDropped`: a player can change the character without leaving.

## One script for several frameworks

`fivemforge new bridge <name>` writes a small resource with one adapter for ESX, QBCore, Qbox, ox_core, ND_Core and a server without a framework. Your scripts add `shared_script '@<name>/init.lua'` and call `Bridge.getMoney(src, 'cash')`, `Bridge.removeMoney`, `Bridge.addItem`, `Bridge.getJob`, `Bridge.notify`, the same everywhere. Choose what goes in with `--set items=no`, `--set licences=yes`, `--set vehicles=yes`. Prove a script on each:

```
fivemforge test <script> --framework esx --lib <folder with the bridge>
```

If you detect frameworks yourself, ask for `qbx_core` before `qb-core`: Qbox answers for both names.

## Moving a script to another framework

```
fivemforge port <resource> --to qbox
```

Writes a converted copy next to the original and runs `check`, `boot` and its tests on the new framework. To another core: `guide custom-framework#moving-scripts-to-it`. `by_hand` lists each line without an equivalent. Typical ones:

- SQL on `users`, `players`, `owned_vehicles`, `player_vehicles`: tables and columns differ. Replace it by an export where one exists.
- Saved properties of vehicles: three shapes exist. ox_lib (Qbox, ox_core, ND) stores extras as 0 for on and 1 for off, ESX and QBCore as true for on, and doors, tyres and roof livery have other names. Convert saved rows once.
- Metadata of items on ESX without ox_inventory, dirty money, gangs: no equivalent. Decide what the script should do instead.
- Usable items on ox_core and ND: they stand in `ox_inventory/data/items.lua`, not in code.
- Items, jobs and shops the script expects must exist on the new server: `fivemforge add item`, `fivemforge add job`.

Write a few tests first (`fivemforge guide testing`); they run before and after, and show what changed.

## Moving a server with its players

Only QBCore to Qbox has an official way. Try it on a copy (`fivemforge db dump`): set all tables to the collation `utf8mb4_unicode_ci`, else the import ends with errno 150, import the Qbox SQL, then run the converter commands Qbox documents while nobody is online. Any other direction needs a script of your own for identifiers, money, jobs and items; most servers start fresh instead.

## Characters

Change the screen, not the login: each framework loads, saves and counts characters itself.

| | Select or create | Turn the built-in screen off |
|---|---|---|
| ESX | server: `TriggerEvent('esx:onPlayerJoined', src, 'char1', identity)`, identity only for a new one | replace `esx_multicharacter`; with it identifiers read `char1:<licence>` |
| QBCore | server: `QBCore.Player.Login(src, citizenid)`, or `false` and the data of a new one | replace `qb-multicharacter` |
| Qbox | server: `exports.qbx_core:Login(src, citizenid, newData)` | `useExternalCharacters` in `qbx_core/config/client.lua` |
| ox_core | client: `TriggerServerEvent('ox:setActiveCharacter', charId or { firstName, lastName, gender, date })` | `setr ox:characterSelect 0` (a client reads it), then listen to `ox:startCharacterSelect` |

The two rules that keep accounts safe; bucket, spawn and deleting: `fivemforge guide characters`.

1. The server reads the list by the player's own licence. For some players the licence changes since June 2026, so an own system also stores `fivem:`, the Cfx.re account, and lets staff join two accounts. A character id from the client is only a choice from that list; check it again when it comes back.
2. One login at a time per player. A second click or a relog during the load must not load twice.

`fivemforge new characters` makes such a screen for QBCore, Qbox and servers without a framework; `fivemforge new framework` has one built in.

## Vehicles a character owns

| | Give one | Keys |
|---|---|---|
| ESX | `INSERT INTO owned_vehicles (owner, plate, vehicle, type, stored, parking)` | none in the core; key scripts listen to `esx_garage:giveKeys (src, plate)` |
| QBCore | `INSERT INTO player_vehicles (license, citizenid, vehicle, hash, mods, plate, garage, state)` | `exports['qb-vehiclekeys']:GiveKeys(src, plate)` |
| Qbox | `exports.qbx_vehicles:CreatePlayerVehicle({ model, citizenid, garage, props })` | `exports.qbx_vehiclekeys:GiveKeys(src, vehicle)`: the entity, not the plate |
| ox_core | `Ox.CreateVehicle({ model = model, owner = charId, stored = garage })` | the owner has them |
| ND_Core | `exports.ND_Core:setVehicleOwned(charid, props, stored, plate)` | `exports.ND_Core:giveVehicleAccess(src, vehicle, true)` |

The full statements with their values: `fivemforge api vehicle.give`. One car for one character: `fivemforge add owned-vehicle`. All steps from the file to the garage: `fivemforge guide ownership`.

- The plate is made on the server, checked against the table, and unique there. At most eight characters.
- Insert first, then take the money, and delete the row when that fails: a server that stops in between has then taken nobody's money. `new vehicle-shop` does it.
- Taking a car out is one guarded step: `UPDATE player_vehicles SET state = 0 WHERE plate = ? AND citizenid = ? AND state = 1`. Spawn only when exactly one row changed. That line stops duplicated cars.
- Delete the entity first, then mark the car as stored.
- Add-on cars must be known: `shared/vehicles.lua` on QBCore and Qbox, `common/data/vehicles.json` on ox_core. `fivemforge add vehicle` writes the first two.
