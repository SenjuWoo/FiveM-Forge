# {{title}}

A driving job. Players rent a van for a deposit, bring parcels to addresses the server picks, get paid per stop by distance, and get the deposit back with the van. The server checks place, van and travel time, so teleporting does not pay. A deposit that a crash or a restart cut off comes back at the next visit to the depot.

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
- `{{core}}`, the core of this server made with `fivemforge new framework`. For another core change the calls in `server/framework/own.lua`
--@end

ox_target is used when it starts before this resource; without it players press a key.

## Install

1. Copy the folder `{{name}}` into `resources`.
2. Set the depot, deposit and addresses in `config/shared.lua`; van, pay and job in `config/server.lua`.
3. Add `ensure {{name}}` to `server.cfg`, after the resources named above.

Texts are in `locales/`. The language is the one of ox_lib: `setr ox:locale de` in `server.cfg`.

## For other scripts (server)

```lua
AddEventHandler('{{name}}:delivered', function(src, pay) end)
AddEventHandler('{{name}}:suspicious', function(src, metres, milliseconds) end) -- faster than Config.FastestSpeed allows
```
