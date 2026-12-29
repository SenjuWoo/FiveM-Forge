# {{title}}

--@if kind=panel
A window with the players who are online: search, a private message, settings. It is made to be filled with your own content.
--@else if kind=tablet
A tablet with apps: notes, a list of places that sets the waypoint, settings. An app is one entry in the page and one file of its own.
--@else if kind=shop
A shop with a basket. The page only says what a player wants; place, prices, money and room in the pockets are checked on the server.
--@else if kind=inventory
Pockets, the ground, a glove box and a trunk, with slots to drag things between. The server moves every item; the page only asks.
--@else if kind=records
A terminal for records: people, vehicles, entries with a date, and a chart. Made for police, doctors or a library.
--@else if kind=scoreboard
Who is online, with their jobs and the ping, and how many are on duty.
--@else if kind=wheel
A wheel of actions around the middle of the screen, with a second ring behind a field.
--@else if kind=lock
Five small games of skill for other scripts: a needle, pins of a lock, a code, wires, a sequence of lamps. The script waits for the answer.
--@else if kind=toasts
Messages at the edge of the screen for all scripts, in one look, with sounds, a counter for repeated ones, and a progress bar.
--@else if kind=sign
Signs on walls: price lists, opening hours, timetables and posters, which scripts and admins change while the server runs.
--@else if kind=map
The city as a map to drag and zoom, with places, a search, and a waypoint with one press.
--@else
Questions for other scripts: a confirmation, a form, a list. The script waits for the answer.
--@end

--@if kind!=sign,toasts
It works with mouse, keyboard and controller, and closes when the player dies or opens the pause menu.
--@end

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
--@else if kind=wheel,scoreboard

Players hold the key in `config/shared.lua`.
--@else if kind=inventory,map,records

Players open it with the key in `config/shared.lua`.
--@end
--@if kind=records&framework=standalone
Who may open it says `server.cfg`: `add_ace group.police {{name}}.open allow`.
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
--@if kind=lock
## Use it

In a server script. Only this way is anything of value safe, because the server knows the puzzle and the time:

```lua
if exports['{{name}}']:start(src, 'pins', { level = 3 }) then giveLoot(src) end
```

In a client script, for things that are worth nothing: `exports['{{name}}']:play('timing', { level = 1 })`.
The games are `timing`, `pins`, `code`, `wires` and `sequence`, the levels 1 to 5. Both calls wait for the end; call them in a thread or an event handler.

--@end
--@if kind=toasts
## Use it from a client script

```lua
exports['{{name}}']:notify({ title = 'Garage', text = 'Your car is ready.', tone = 'good' }) -- good, bad, warn, info
exports['{{name}}']:announce({ title = 'Storm warning', text = 'Stay inside until six.' })
exports['{{name}}']:prompt('E', 'Open the door') -- and prompt() takes it away
if exports['{{name}}']:progress({ label = 'Repairing', seconds = 8, cancel = true }) then finish() end
```

--@end
--@if kind=wheel
## Use it from a client script

```lua
local value = exports['{{name}}']:open({ { label = 'Left', icon = 'arrow-left', value = 'left' }, { label = 'Right', icon = 'arrow-right', value = 'right' } })
```

--@end
--@if kind=scoreboard
## Fill it from a server script

```lua
exports['{{name}}']:set(src, 'kills', 12)   -- a column of config/scoreboard.lua
--@if framework=standalone
exports['{{name}}']:tile('police', 3)       -- a number above the list
--@end
exports['{{name}}']:title('Round 3')
```

--@end
--@if kind=records
## Write a file from a server script

`exports['{{name}}']:add('people', { name = 'Teo Lindqvist', status = 'wanted' }, 'Dispatch')`, with the sections and fields of `config/records.lua`.

--@end
--@if kind=inventory
## Use it from a server script

`exports['{{name}}']:add(src, 'water', 2)`, `:remove(src, 'water', 1)` and `:count(src, 'water')`. What an item does when it is used stands at the end of `client/inventory.lua`.

One inventory on a server is enough: this one is for servers without a framework, or as the start of your own.

--@end
--@if kind=sign
## Hang and change them

1. Set `Config.Place = true` in `config/sign.lua` and restart the resource.
2. In the game look at a wall and type `/{{ident}}_here prices`. The sign hangs there, for you only.
3. The F8 console shows the line for `config/sign.lua`. Put it there, and set `Config.Place` back.

An admin changes the words with `/{{ident}} prices title Happy hour`, and `/{{ident}} prices reset` brings back those of the config. That needs `add_ace group.admin command.{{ident}} allow` in `server.cfg`. A server script does it like this:

```lua
exports['{{name}}']:set('prices', { rows = { { 'Coffee', '$5' }, { 'Soup', 'sold out', 'bad' } }, note = false })
exports['{{name}}']:reset('prices')
```

A poster is a picture in `web/pictures/`. Every sign that is near is one more page: three at a time are enough. A sign is flat and gives no light of its own; the frame, a pole or a lamp are props of the map.

--@end
--@if kind=map
## The real map

At first the page draws the coast. `fivemforge ui map --into <this folder>` puts the map of your own game into `web/map.webp`. That picture belongs to the game: keep it on your server, do not publish it.

--@end
## Settings

| Where | What |
|---|---|
--@if kind=panel,tablet
| `config/shared.lua` | the key, the languages a player can choose, a colour of your own |
--@else if kind=shop
| `config/shared.lua` | the key, the language, a colour of your own |
| `config/shop.lua` | places, goods, prices, the most of one item in one purchase, map blip |
--@else if kind=sign
| `config/shared.lua` | the language, a colour of your own |
| `config/sign.lua` | the signs, from how far they are seen, how many at once, how bright at night |
--@else if kind=dialog
| `config/shared.lua` | the language, a colour of your own, the demo command |
--@else
| `config/shared.lua` | the key, the language, a colour of your own |
| `config/{{kind}}.lua` | everything else, with an example of each |
--@end
--@if kind=tablet
| `config/tablet.lua` | the places on the list, how many notes fit |
--@end
| `locales/` | every text; another language is one more file |
| `web/kit/look.css` | the look: colours, corners, fonts, at the top. Another one: `fivemforge ui wear noir --into <this folder>` |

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
