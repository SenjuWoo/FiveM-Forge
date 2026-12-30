---
title: From a car file to a car somebody owns
summary: Every step from the streamed model to a car in a garage on ESX, QBCore, Qbox, ox_core and ND_Core; giving a character a car, plates, keys, saved colours and tuning, moving a vehicle table to another framework
group: vehicles
keywords: owned vehicle, owned_vehicles, player_vehicles, give car, add car to dealer, vehicle shop, garage, plate, keys, vehiclekeys, impound, properties, props, mods, extras, livery, convert, migrate vehicles, setvehicleproperties
runs: yes
---
## The chain

```
model streams -> framework knows it -> dealer sells it -> row with owner and plate -> server spawns it -> keys -> garage -> tuning is saved
```

A car that is missing one step streams, but cannot be bought, stored or locked. Commands for each step:

| Step | Command |
|---|---|
| the file is sound | `fivemforge check <car>`, `fivemforge vehicle check <car>` |
| framework and dealer | `fivemforge add vehicle <model> --server <server> --price 85000 --category sports` |
| a dealer of your own | `fivemforge new vehicle-shop <name>` |
| one character gets one car | `fivemforge add owned-vehicle <model> --server <server> --character <id> --garage <garage>` |
| list, take out, put away | `fivemforge new garage <name>`, or the garage the server has |
| tuning saved by another framework | `fivemforge convert-props <file> --to qbox` |

`add` answers with `done_when`: what is left to do and to look at.

## Where each step lives

| | ESX | QBCore | Qbox | ox_core | ND_Core |
|---|---|---|---|---|---|
| Models | tables `vehicles`, `vehicle_categories` | `qb-core/shared/vehicles.lua` | `qbx_core/shared/vehicles.lua` | `common/data/vehicles.json` | any |
| Owned | `owned_vehicles` | `player_vehicles` | `player_vehicles` | `vehicles` | `nd_vehicles` |
| Owner | `identifier` | `citizenid` | `citizenid` | `charId` or `group` | character id |
| Look | `vehicle` | `mods` | `mods` | `data.properties` | `properties` |
| In the garage | `stored` 1, `parking` | `state` 1, `garage` | `state` 1, `garage` | `stored` = its name | `stored` 1 |
| Out | `stored` 0 | `state` 0 | `state` 0 | `stored` NULL | `stored` 0 |
| Make a row | insert | insert | `exports.qbx_vehicles:CreatePlayerVehicle` | `Ox.CreateVehicle` | `NDCore.setVehicleOwned` |
| Keys belong to | nothing in the core | the plate | the vehicle | nothing: compare the owner | the vehicle |

## What goes wrong

- **The dealer does not show it (ESX).** Its category has to exist in `vehicle_categories`; `esx_vehicleshop` reads the tables when it starts.
- **It is sold and then nothing appears (QBCore, Qbox).** Other resources read `shared/vehicles.lua` when they start: restart the server, not only the shop. On Qbox `type` has to be in the entry.
- **`Failed to create vehicle '...' (model is invalid)` (ox_core).** The model is not in `common/data/vehicles.json`. With `ox:debug` on, an admin runs `/parsevehicles` in the game; it measures new models and writes the file.
- **The resource with the car starts after the shop.** Put its `ensure` above.
- **A boat or a plane is in no garage (ESX).** `esx_vehicleshop` stores everything as `car`; `add owned-vehicle --type boat` writes the right word.
- **All cars are in the impound after a restart (ESX, ox_core).** `esx_garage` moves every row with `stored = 0` there when it stops. ox_core does it for the cars a script created when that script stops.
- **The key script prints an error.** `qb-vehiclekeys:server:AcquireVehicleKeys` takes a network id now, not a plate. On the server call `exports['qb-vehiclekeys']:GiveKeys(src, plate)`, on Qbox `exports.qbx_vehiclekeys:GiveKeys(src, vehicle)`, on ESX `TriggerEvent('esx_garage:giveKeys', src, plate)`.

## Give a character a car from a script

The plate is the name of the car in most tables: 8 characters at most, unique, and checked in the table before it is used. The server decides the model, never a client.

```lua
-- server
RegisterCommand('givecar', function(src, args)
    local target, model = tonumber(args[1]), args[2]
    local player = target and exports.qbx_core:GetPlayer(target)
    if not player or not model or not exports.qbx_core:GetVehiclesByName(model) then return end

    local id = exports.qbx_vehicles:CreatePlayerVehicle({ model = model, citizenid = player.PlayerData.citizenid, garage = 'pillboxgarage' })
    print(id and ('%s got %s'):format(target, model) or 'no vehicle was written')
end, true)
```

The other frameworks: `add owned-vehicle --dry-run` shows the SQL or the call for yours. A script for several frameworks takes `Bridge.giveVehicle` from `fivemforge new bridge <name> --set vehicles=yes`.

## Colours and tuning

Only a client that owns the vehicle can read and set them: `lib.getVehicleProperties(vehicle)`, `ESX.Game.GetVehicleProperties(vehicle)`, `QBCore.Functions.GetVehicleProperties(vehicle)`. The three tables look alike and are not:

| | ox_lib (Qbox, ox_core, ND_Core) | QBCore | ESX |
|---|---|---|---|
| extra 1 on | `extras[1] = 0` | `extras['1'] = true` | `extras['1'] = true` |
| burst tyres | `tyres` | `tireBurstState`, `tireBurstCompletely` | `tyreBurst` |
| livery | `modLivery` and `livery` | `modLivery` | `modLivery`, `livery` |
| roof livery | `modRoofLivery` | `liveryRoof` | `modRoofLivery` |
| broken doors | `doors` | `doorStatus` | `doorsBroken` |
| mods 17, 19, 21 | `modNitrous`, `modSubwoofer`, `modHydraulics` | `modKit17`, `modKit19`, `modKit21` | as ox_lib |

Copied from ESX or QBCore to Qbox, every extra is on. `convert-props` translates one car or a whole table.

A tuning shop has to take the look from a client. Before saving it, compare model and plate with the row, look up the price of what changed, and limit the size of the table. A garage needs none of that: `new garage` reads condition and plate on the server.

## Move a vehicle table to another framework

1. Stop the server and make a backup of the database.
2. Export the table as `.json` or `.csv` with the tool you use for the database.
3. Write `owners.json`: old owner to new owner, `{ "char1:0a1b": "ABC12345" }`.
4. `fivemforge convert-props owned_vehicles.json --to qbox --garage pillboxgarage --owners owners.json --server <server> --out player_vehicles.json`
5. Read `left_out`: rows without an owner, with a broken look or a model nobody knows.
6. Import the file, start the server, take three cars out: one with extras, one with a livery, one motorcycle.

## Done when

1. `fivemforge check` passes for the car and for the framework files; the SQL runs twice without an error.
2. Offline: buy with enough money, with too little, a model the shop does not sell, and from afar. `new vehicle-shop` brings these tests.
3. The row has a plate of its own and a look that can be read.
4. In the game: buy, drive, store, take out, restart the server, take out again, change a colour, and it stays.
