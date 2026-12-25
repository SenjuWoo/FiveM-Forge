# {{title}}

Players rob the registers of stores. The server decides everything: police on duty, cooldowns, the timer, whether the robber stayed, and the money. The police get an alert with a blip.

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
2. Set the police jobs, their minimum, the cooldowns and the reward in `config/server.lua`, and the places in `config/shared.lua`.
3. Add `ensure {{name}}` to `server.cfg`, after the resources named above.

Cooldowns survive a restart. To forget them, stop the script and delete its keys from the server's key-value store, or set the cooldowns to 0 for a moment.

Texts are in `locales/`. The language is the one of ox_lib: `setr ox:locale de` in `server.cfg`.

## For other scripts (server)

A dispatch system listens to the first event and draws its own alert.

```lua
AddEventHandler('{{name}}:started', function(src, placeId, coords) end)
AddEventHandler('{{name}}:finished', function(src, placeId, amount) end)
AddEventHandler('{{name}}:stopped', function(src, placeId, reason) end) -- left, dead, cancelled or dropped
```
