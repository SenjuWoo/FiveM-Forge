# {{title}}

Players gather materials at places that grow back, and turn them into items at benches. The server measures the time, checks the place, the job and the materials, and gives everything back when a step fails.

## Needs

- A FiveM server with OneSync
- ox_lib
--@if framework=auto
- One of qbx_core, ox_core, es_extended or qb-core with qb-inventory. The script finds the running one at its own start.
--@end
--@if framework=esx
- es_extended
--@end
--@if framework=qbcore
- qb-core and qb-inventory
--@end
--@if framework=qbox
- qbx_core and ox_inventory
--@end
--@if framework=ox
- ox_core and ox_inventory
--@end
--@if framework=own
- `{{core}}`, the core of this server made with `fivemforge new framework`, and ox_inventory with the bridge of that core. For another core change the calls in `server/framework/own.lua`
--@end
- The items named in `config/shared.lua`. The example uses `iron_ore`, `iron_bar` and `weapon_crowbar`; the first two are new and must be added to your inventory.

ox_target is used when it starts before this resource; without it players press a key.

## Install

1. Copy the folder `{{name}}` into `resources`.
2. Set the spots, recipes and benches in `config/shared.lua`, and how much a spot gives in `config/server.lua`.
3. Add `ensure {{name}}` to `server.cfg`, after the resources named above.

Texts are in `locales/`. The language is the one of ox_lib: `setr ox:locale de` in `server.cfg`.

## For other scripts (server)

```lua
AddEventHandler('{{name}}:crafted', function(src, recipeId, amount) end)
```
