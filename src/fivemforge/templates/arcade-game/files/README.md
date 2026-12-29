# {{title}}

Arcade machines that stand in the city and show the game on their own screen. Who walks up sees what the player in front of it does; who plays pays, and the best scores of the server stand on the board.

## Needs

--@if framework=esx
es_extended.
--@else if framework=qbcore
qb-core.
--@else if framework=qbox
qbx_core.
--@else if framework=ox
ox_core.
--@else if framework=own
`{{core}}`, the core of this server made with `fivemforge new framework`. For another core change the calls in `server/framework/own.lua`.
--@else if framework=auto
One of es_extended, qb-core, qbx_core or ox_core. The script finds the running one when it starts.
--@else
Nothing.
--@end

## Install

Put the folder into `resources` and `ensure {{name}}` into `server.cfg`. The first machines stand at Del Perro Pier.

## Place machines

Stand where the player should stand, look at the machine you imagine, and type as an administrator:

| Command | Does |
|---|---|
--@if game=all
| `/{{ident}}_place snake classic` | a machine with this game: snake, runner, blocks, match, cards, racer, shooter, quiz |
--@else
| `/{{ident}}_place {{game}} classic` | a machine |
--@end
| `/{{ident}}_remove` | takes the nearest placed one away |

Placed machines stay after a restart. The bodies are `classic`, `two`, `three`, `four` and `five`, all from the game itself; `config/cabinets.lua` says which model each one is and holds the machines that are always there.
The commands belong to who may use them: `add_ace group.admin command.{{ident}}_place allow`, and the same with `_remove`.

## Settings

| Where | What |
|---|---|
| `config/shared.lua` | the price of a round, cash or bank, the language |
| `config/cabinets.lua` | machines, their bodies, from how far the screens are lit |
| `config/games.lua` | the most points a round and a second can bring |
--@if game=quiz,all
| `config/questions.lua` | the questions; the first answer is the right one, players see them mixed |
--@end

A screen in the world is a browser of its own. Only machines nearby are lit, and machines of the same body share one: at most five run at a time.

## Records and cheating

--@if game=cards,quiz,all
The cards and the quiz are played on the server: the page only shows them.
--@end
--@if game!=cards&game!=quiz
The other games run on the PC of the player. The server knows how long a round took and refuses more points than `config/games.lua` allows for that time. That stops the crude cheat, not the patient one: do not pay real value for a place on the board without looking at it.
--@end

For other scripts:

```lua
AddEventHandler('{{name}}:finished', function(src, game, score, record) end) -- record: the best this player ever had
AddEventHandler('{{name}}:decided', function(duel, score) end) -- duel.game, duel.name, duel.score: the challenge; score: the answer to it
exports['{{name}}']:board('snake', 10)  -- the best ten
exports['{{name}}']:clear('snake')      -- a new season
```

## A game of your own

A game is one file in `web/games/`, and one line each in `web/games/index.js`, `config/games.lua` and `locales/`. The kit calls its `update(dt, input, api)` 60 times in every second, however fast the screen is, and `draw(g, api)` for every picture. `web/kit/arcade.js` has sprites from letters, sounds, sparks, numbers in a fixed order for fair duels, and the buttons of keyboard, mouse, touch and controller. Start from `web/games/snake.js`, the shortest.

`fivemforge ui` plays each game and takes pictures; `fivemforge guide games` explains the kit.
