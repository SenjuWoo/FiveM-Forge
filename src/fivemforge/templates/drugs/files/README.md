# {{title}}

Players sell drugs to people on the street. The server picks product, amount and price, checks that the customer is a real pedestrian next to the player who was not asked before, and swaps goods for money in one step.

## Needs

- A FiveM server with OneSync
- ox_lib
--@if framework=auto
- One of qbx_core, ox_core, es_extended or qb-core. The script finds the running one at its own start.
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
- The items named in `config/server.lua`. The example uses `weed_bag`, `coke_bag` and `meth_bag`; add them to your inventory or put your own names there.

With ox_target the option shows on people. Without it players press a key next to somebody (G, changeable in the game's key settings).

## Install

1. Copy the folder `{{name}}` into `resources`.
2. Set products, prices, the chances and the police jobs in `config/server.lua`.
3. Add `ensure {{name}}` to `server.cfg`, after the resources named above.

Texts are in `locales/`. The language is the one of ox_lib: `setr ox:locale de` in `server.cfg`.

## For other scripts (server)

```lua
AddEventHandler('{{name}}:sold', function(src, item, count, pay) end)
AddEventHandler('{{name}}:reported', function(src, coords) end) -- somebody called the police: for your dispatch
```
