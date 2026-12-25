# {{title}}

A vehicle dealer. The customer looks at the vehicles through a camera, changes the colour, drives one for a minute and buys it. The server decides about price, stock and place, writes the vehicle before it takes the money, and deletes it again when the customer cannot pay or has left.

## Needs

- A FiveM server with OneSync
- ox_lib and oxmysql
- optional: ox_target. It has to start before this resource, else players press a key
--@if framework=esx
- es_extended with its table `owned_vehicles`; key scripts that listen to `esx_garage:giveKeys` get the keys
--@end
--@if framework=qbcore
- qb-core, qb-inventory and the table `player_vehicles`; `qb-vehiclekeys` gets the keys when it runs
--@end
--@if framework=qbox
- qbx_core, qbx_vehicles and ox_inventory; `qbx_vehiclekeys` gets the keys when it runs
--@end
--@if framework=ox
- ox_core and ox_inventory. ox_core creates only models that its `common/data/vehicles.json` lists
--@end
--@if framework=own
- `{{core}}`, a core made with `fivemforge new framework`. It has the table of the vehicles and spawns them
--@end

A garage script brings the vehicles out again. Payment by instalments is not part of this script.

## Install

1. Copy the folder `{{name}}` into `resources`.
2. Set shops, prices and colours in `config/shared.lua`, payment and test drive in `config/server.lua`.
3. Add `ensure {{name}}` to `server.cfg`, after the resources named above and after those that bring your added vehicles.

| Setting of a shop | Meaning |
| --- | --- |
| `counter` | where the list opens |
| `preview` | where the chosen vehicle stands; the camera is placed from `Config.Camera` |
| `delivery` | places for new vehicles; when all are taken, the vehicle waits in the garage |
| `testDrive` | where a test drive starts; without it the shop has none |
--@if framework=esx
| `garage` | the garage a new vehicle belongs to; without it every garage offers it |
--@else
| `garage` | the garage a new vehicle belongs to, by the name your garage script gives it |
--@end
--@if framework=own
| `type` (of a vehicle) | `bike`, `boat`, `heli`, `plane` ...; a car needs none. `fivemforge data vehicles <model>` has it |
--@end
| `stock` (of a vehicle) | how many are sold in all. What was sold is counted in the table `{{ident}}_sold` |

--@if framework=qbcore
Every model has to be in `qb-core/shared/vehicles.lua`, or garages cannot bring it out.

--@end
--@if framework=qbox
Every model has to be in `qbx_core/shared/vehicles.lua`, with its `type`, or garages cannot bring it out.

--@end
--@if framework=ox
When this script stops, ox_core moves the vehicles it brought out into the impound.

--@end
--@if framework=own
There is no key script for `{{core}}` by itself: give keys in the event `{{name}}:keys`, if your server has some.

--@end
Texts are in `locales/`. The language is the one of ox_lib: `setr ox:locale de` in `server.cfg`.

## For other scripts (server)

```lua
AddEventHandler('{{name}}:bought', function(src, shopId, model, price, plate) end)
AddEventHandler('{{name}}:keys', function(src, vehicle, plate) end) -- a bought vehicle or a test drive appeared
```
