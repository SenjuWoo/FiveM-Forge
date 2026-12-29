# {{title}}

--@if game=all
Eight games in one app: snake, runner, blocks, gems, cards, racer, shooter and quiz. Records for the whole server, and duels: a player sends the own score to a friend, who has to beat it.
--@else
A game for the phone, with records for the whole server and duels: a player sends the own score to a friend, who has to beat it.
--@end

## In which phone

lb-phone, qs-smartphone, yseries, gksphone, 17mov_Phone, npwd and src-phone are found by themselves, also when they start later or restart. Without one of them `/{{ident}}` opens the app in a phone of its own.

The calls follow the documentation of each phone. No phone script is part of the tests, so look at it once in yours: is the icon there, does the app open, does it close. When a phone refuses the app, F8 shows its answer. Another phone is one more entry at the top of `client/phone.lua`.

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

Put the folder into `resources` and `ensure {{name}}` into `server.cfg`.

## Settings

| Where | What |
|---|---|
| `config/shared.lua` | name, text and colour of the app, the command, the language |
| `config/games.lua` | the most points a round and a second can bring |
--@if game=quiz,all
| `config/questions.lua` | the questions; the first answer is the right one, players see them mixed |
--@end
| `web/icon.svg` | the picture on the home screen |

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
