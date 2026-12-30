# {{title}}

A tuning shop. The driver stands in the workshop, tries parts, paint, neon, window tint, plates, rims, extras, liveries, stance and engine levels on the vehicle, and pays for what stays. The server decides about place, job, owner and price, takes the money, and keeps the work under the number plate, so it is back whenever the vehicle comes out of a garage.

## Needs

- A FiveM server with OneSync
- ox_lib and oxmysql
--@if framework=esx
- es_extended with its table `owned_vehicles`
--@end
--@if framework=qbcore
- qb-core, qb-inventory and the table `player_vehicles`
--@end
--@if framework=qbox
- qbx_core, qbx_vehicles and ox_inventory
--@end
--@if framework=ox
- ox_core and ox_inventory
--@end
--@if framework=own
- `{{core}}`, a core made with `fivemforge new framework`
--@end

## Install

1. Copy the folder `{{name}}` into `resources`.
2. Set workshops, prices and choices in `config/shared.lua`, payment in `config/server.lua`.
3. Add `ensure {{name}}` to `server.cfg`, after the resources named above.

| Setting of a workshop | Meaning |
| --- | --- |
| `place` | where the vehicle has to stand |
| `job`, `grade`, `duty` | who may work there; without `job` every driver can |
| `menus` | which menus it offers, for example `{ 'wheels', 'stance' }`; without it all |
| `factor` | every price times this |

A vehicle shows only the parts its model has. Parts of your own: `fivemforge vehicle part <resource> --generate wing,skirts`.

Height, track and camber are set by every client for the vehicles near it. They change the look, not how the vehicle drives. Wheels that stand out too far go through the wings: keep `from` and `to` small.

The table `{{ident}}_work` holds one row for each plate. Delete the row and the vehicle comes back as its garage saved it.

Texts are in `locales/`, the names of menus and parts in `config/shared.lua`. The language is the one of ox_lib: `setr ox:locale de` in `server.cfg`.

## For other scripts (server)

```lua
AddEventHandler('{{name}}:fitted', function(src, workshop, plate, key, choice, price) end)
```
