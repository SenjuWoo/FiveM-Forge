# {{title}}

Garages for the vehicles your players own. The server spawns the vehicle, saves the condition when it is parked, and never gives the same vehicle out twice.

## Needs

- A FiveM server with OneSync
- ox_lib and oxmysql
- optional: ox_target. It has to start before this resource, else players press a key
--@if framework=esx
- es_extended with its table `owned_vehicles` (`parking` and `pound` are used)
--@end
--@if framework=qbcore
- qb-core, qb-inventory and the table `player_vehicles`; `qb-vehiclekeys` gets the keys when it runs
--@end
--@if framework=qbox
- qbx_core, ox_inventory and the table `player_vehicles`; `qbx_vehiclekeys` gets the keys when it runs
--@end
--@if framework=own
- `{{core}}`, a core made with `fivemforge new framework`. It has the table of the vehicles and spawns them
--@else

Do not run a second garage script on the same table.
--@end

## Install

1. Copy the folder `{{name}}` into `resources`.
2. Set your garages in `config/shared.lua` and the rules in `config/server.lua`.
3. Add `ensure {{name}}` to `server.cfg`, after the resources named above.

| Setting | Meaning |
| --- | --- |
| `Config.Shared` | every garage offers every vehicle, or a vehicle waits where it was parked |
| `Config.RecoverPrice` | fee for a vehicle that is out but no longer exists |
--@if framework=own
| `Config.Impound` | the garage name under which your police or tow script puts a vehicle; it is shown, but nobody can take it |

After a restart of the server or of `{{core}}` all vehicles are back in their garage, without a fee.

```lua
exports['{{core}}']:storeVehicle(id, 'impound') -- impound a vehicle that is out; id = exports['{{core}}']:getVehicleId(entity)
exports['{{core}}']:setVehicleGarage(id, 'motel') -- release it to a garage
```
--@else
| `Config.ReturnOnStart` | after a server restart, vehicles that were out are back |

Impounded vehicles are shown, but your police or impound script has to release them.
--@end

Texts are in `locales/`. The language is the one of ox_lib: `setr ox:locale de` in `server.cfg`.

## For other scripts (server)

```lua
AddEventHandler('{{name}}:spawned', function(src, vehicle, plate) end)
--@if framework=own,esx
-- keys: this script gives none, give them here when your server has a key script
--@end
```
