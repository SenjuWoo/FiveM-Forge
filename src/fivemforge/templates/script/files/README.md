# {{title}}

Supply points on the map. A player who stands at one takes the supplies once per cooldown; the server checks the place, the time and the reward.

## Needs

- A FiveM server with OneSync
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
--@if ui=ox
- ox_lib
--@end
--@if database=yes
- oxmysql. The table `{{ident}}_cooldowns` is created at the first start.
--@end

## Install

1. Copy the folder `{{name}}` into `resources`.
--@if framework!=standalone
2. Make sure the items in `config/server.lua` exist on your server.
3. Add `ensure {{name}}` to `server.cfg`, after the resources named above.
--@else
--@if ui=ox
2. Add `ensure {{name}}` to `server.cfg`, after the resources named above.
--@else if database=yes
2. Add `ensure {{name}}` to `server.cfg`, after the resources named above.
--@else
2. Add `ensure {{name}}` to `server.cfg`.
--@end
--@end

## Settings

| File | What is in it |
| --- | --- |
| `config/shared.lua` | the points, the distance |
| `config/client.lua` | key, marker |
| `config/server.lua` | reward and cooldown; never sent to players |
| `locales/*.json` | texts. Copy `en.json` to add a language |

--@if ui=ox
The language is the one of ox_lib: `setr ox:locale de` in `server.cfg`.
--@else
The language is `Config.Locale` in `config/shared.lua`.
--@end
--@if example=full

## For admins

`/{{ident}}_reset <player id>` clears the cooldowns of a player. In `server.cfg`:

```cfg
add_ace group.admin command.{{ident}}_reset allow
```

## For other scripts (server)

```lua
exports['{{name}}']:cooldownLeft(src, 'airport') -- seconds, 0 when the point is free

AddEventHandler('{{name}}:claimed', function(src, pointId) end)
```
--@end
--@if repository!=none

The server console says when a newer release is on GitHub.
--@end
