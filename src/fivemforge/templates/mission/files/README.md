# {{title}}

A contact sends a player to a guarded truck. Whoever drives it back in time gets paid, less for a damaged one. The server creates the truck and the guards when the player comes near, follows the mission itself, and removes everything at the end.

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
- qb-core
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
2. Set reward, time and guards in `config/server.lua`, contact and drop-off in `config/shared.lua`.
3. Add `ensure {{name}}` to `server.cfg`, after the resources named above.

A new site needs two entries in the same order: `Config.Sites` (what the player is told) and `Config.Spots` (truck and guards).

Texts are in `locales/`. The language is the one of ox_lib: `setr ox:locale de` in `server.cfg`.

## For other scripts (server)

```lua
AddEventHandler('{{name}}:finished', function(src, result, amount) end) -- done, time, dead, lost, cancelled or dropped
```
