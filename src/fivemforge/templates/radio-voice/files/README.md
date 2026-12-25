# {{title}}

A radio with channels for jobs and for everybody. The server decides who hears whom: the item, the job, the grade and the duty count when a player tunes in and all the time after that. The same folder runs on FiveM for GTA V Legacy, through pma-voice, and on FiveM for GTA V Enhanced, through the voice of the server itself.

| | Legacy | Enhanced |
|---|---|---|
| Channels, jobs, item, menu, calls, muting | this script | this script |
| Whisper, normal, shout | pma-voice | this script |
| Talk key, animation, clicks | pma-voice | this script |
| Volume of the radio | in the menu | not possible |

## Needs

- A FiveM server with OneSync
- ox_lib
- pma-voice, on Legacy only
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

## Install

1. Copy the folder `{{name}}` into `resources`.
2. Set the job channels in `config/server.lua`, the item and the talking ranges in `config/shared.lua`.
3. `server.cfg` on Legacy:

   ```
   ensure pma-voice
   ensure {{name}}
   ```

   `server.cfg` on Enhanced, without pma-voice:

   ```
   set sv_voiceChat true
   voice_internal
   ensure {{name}}
   ```

   Do not set `sv_mumble` there: with it every client can listen to every channel.
4. The item `radio` must exist in the inventory.
--@if framework=own
   Give it this line in `ox_inventory/data/items.lua`: `server = { export = '{{name}}.use' },`
--@end
--@if framework=ox,auto
   On ox_core give it this line in `ox_inventory/data/items.lua`: `server = { export = '{{name}}.use' },`
--@end
--@if framework=qbox,auto
   The items of the Qbox recipe already have a `radio` that belongs to another script: remove its `client` part.
--@end

Texts are in `locales/`. The language is the one of ox_lib: `setr ox:locale de` in `server.cfg`.

Staff mute a voice with `/voicemute <server id>` and end it with the same command. It needs `add_ace group.admin command.voicemute allow`, and it lasts until the player leaves.

## For other scripts (server)

```lua
exports['{{name}}']:setRadio(src, 1)       -- tunes in when the rules allow it, 0 switches off; returns true or false
exports['{{name}}']:setCall(src, 555123)   -- a telephone call: everybody with the same number hears each other; 0 hangs up
exports['{{name}}']:setMuted(src, true)    -- the voice of this player reaches nobody
```

The state bags of a player are those of pma-voice on both editions: `radioChannel` and `callChannel`, and on Enhanced also `proximity` and the event `pma-voice:radioActive`. A HUD made for pma-voice shows them.
