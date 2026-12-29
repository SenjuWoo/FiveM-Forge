# {{title}}

--@if kind=panel
A window with the players who are online: search, a private message, settings. It is made to be filled with your own content.
--@else if kind=tablet
A tablet with apps: notes, a list of places that sets the waypoint, settings. An app is one entry in the page and one file of its own.
--@else if kind=shop
A shop with a basket. The page only says what a player wants; place, prices, money and room in the pockets are checked on the server.
--@else
Questions for other scripts: a confirmation, a form, a list. The script waits for the answer.
--@end

It works with mouse, keyboard and controller, and closes when the player dies or opens the pause menu.

--@if kind=shop
## Needs

--@if framework=esx
es_extended.
--@else if framework=qbcore
qb-core and qb-inventory.
--@else if framework=qbox
qbx_core and ox_inventory.
--@else if framework=ox
ox_core and ox_inventory.
--@else if framework=own
`{{core}}`, the core of this server made with `fivemforge new framework`, and ox_inventory with the bridge of that core. For another core change the calls in `server/framework/own.lua`.
--@else if framework=auto
One of es_extended, qb-core with qb-inventory, qbx_core, or ox_core. The script finds the running one when it starts.
--@else
Nothing. Every player gets a small wallet, kept in `server/wallet.lua`; replace the functions in there when you have an economy.
--@end

--@end
## Install

--@if kind=shop&framework!=standalone
Put the folder into `resources` and `ensure {{name}}` into `server.cfg`, after the resources named above.
--@else
Put the folder into `resources` and `ensure {{name}}` into `server.cfg`.
--@end
--@if kind=panel,tablet

Players open it with the key in `config/shared.lua` or with `/{{ident}}`.
--@else if kind=shop

Players open it with the key in `config/shared.lua` when they stand at one of the places in `config/shop.lua`.
--@end

--@if kind=dialog
## Use it from a client script

```lua
if exports['{{name}}']:confirm({ title = 'Sell the car?', text = 'You get $4,200.', yes = 'Sell', tone = 'danger' }) then
    TriggerServerEvent('garage:sell', plate)
end

local values = exports['{{name}}']:input({
    title = 'New bill',
    fields = {
        { name = 'reason', label = 'Reason', required = true, max = 60 },
        { name = 'amount', label = 'Amount', type = 'number', min = 1, max = 5000, required = true },
    },
})
if values then TriggerServerEvent('billing:create', values.reason, values.amount) end

local spawn = exports['{{name}}']:choose({
    title = 'Where to?',
    options = { { value = 'airport', label = 'Airport' }, { value = 'pier', label = 'Del Perro Pier', disabled = true } },
})
```

Call them in a thread, an event handler or a command: they wait. A dialog that is closed answers `false` or `nil`, and so does one that could not open because another was open.
Field types are `text`, `number`, `area`, `select` (with `options`), `switch` and `range`. The answer comes from the player's PC, so the server must check it again.

`Config.Demo = true` adds the command `/{{ident}}_demo`, which shows all three.

--@end
## Settings

| Where | What |
|---|---|
--@if kind=panel,tablet
| `config/shared.lua` | the key, the languages a player can choose, the colour of the signs |
--@else if kind=shop
| `config/shared.lua` | the key, the language, the colour of the signs |
| `config/shop.lua` | places, goods, prices, the most of one item in one purchase, map blip |
--@else
| `config/shared.lua` | the language, the colour of the signs, the demo command |
--@end
--@if kind=tablet
| `config/tablet.lua` | the places on the list, how many notes fit |
--@end
| `locales/` | every text; another language is one more file |
| `web/base.css` | colours, sizes and fonts, at the top |

## Work on the page

--@if stack=react
The page in `web/built/` is ready: the server needs neither Node nor a build. To change it, install Node 22.12 or newer and run in `web/`:

```
npm ci
npm run dev      shows the page in your browser with the messages of tests/ui/{{kind}}.json
npm run build    writes web/built/
```

`npm run watch` builds after every change, so that `ensure {{name}}` in the server console shows it in the game. Put `web/built/` and the lock file under version control, not `web/node_modules/`. `web/built/licenses.md` names what is inside.
--@else
There is nothing to build: change the files in `web/`, then `ensure {{name}}` in the server console.
--@end

`fivemforge ui` opens the page without the game, plays the scenarios in `tests/ui/`, and takes pictures at four screen sizes.
