---
title: Scripts out of modules
summary: Put fishing, skills, missions, a dealer, races and more together in one script, wire them to each other, change and update them
group: code
keywords: module, modules, combine, recipe, feature, fishing, hunting, farming, mining, crafting, skills, missions, race, housing, pets, drone, weather, admin panel, economy, minigame, npc
---
A module is one finished feature: config in plain words, server, client, texts in English, German and Spanish, tests, and a page where it needs one. Several of them in one script find each other: what fishing reports, skills and daily tasks count.

```
fivemforge new script harbour --with fishing,skills,dealer --set framework=qbox   a new script out of three
fivemforge add daily harbour                                                       one more, into any script
fivemforge add items harbour --server <server>                                     its items into the inventory
fivemforge check harbour
fivemforge test harbour                                                            the tests of all parts together
```

## Which one

| Wish | Modules |
|---|---|
| fishing, hunting, mining, wood, plants | `fishing`, `hunting`, `mining`, `forestry`, `farming`; any other thing to pick up: `gather` |
| a bench where things are made | `crafting` |
| somebody who buys or sells, with prices that fall and rise | `dealer` |
| a person with questions and answers | `people` |
| missions with steps, enemies, an escort, a time limit | `missions`; together with others: `crew` |
| a round of parcels, a taxi with customers | `delivery`, `taxi` |
| rob a place, with police, loot spots, alarm | `robbery,minigames,dispatch-alert` |
| races with stake and best times | `race` |
| levels, daily and weekly tasks | `skills`, `daily` |
| flats to buy, with keys and storage | `housing` |
| a pet that follows, a camera drone, a photo mode | `pets`, `drone`, `photo` |
| storms, snow, a power cut | `weather` |
| staff panel: reports, warnings, bans | `admin` |
| where money comes from, taxes | `economy` |
| an app in lb-phone, Quasar, yseries, gksphone or 17mov | `phone-app` |
| games with high scores, four in a row against somebody | `arcade` |
| speed cameras with fines | `speed-camera` |
| who is online, how many police work | `scoreboard` |
| numbers for a web page or a bot | `web-stats` |
| a small game before something opens | `minigames`: lockpick, wires, code, memory, timing, rhythm, safe, slide |

Three choices are ready: `new heist <name>`, `new quests <name>`, `new gathering <name>`; add more with `--with`.

`fivemforge recipe` lists all, `fivemforge recipe <name>` shows one with its code. What a module needs comes along by itself.

## Where to change what

| File | Holds |
|---|---|
| `modules/<name>/config.lua` | places, names, looks. Every player receives this file |
| `modules/<name>/config_server.lua` | prices, chances, rewards, rules. Only the server reads it |
| `locales/*.json` | every text; a label in a config may be a text or a key from here |

Three tables mean the same in every module:

```lua
-- a reward: what a player gets. { a, b } is a random number between the two; oneOf picks one, a bigger chance comes more often
reward = { cash = { 50, 100 }, items = { water = 1 }, oneOf = { { chance = 90, items = { fish = 1 } }, { chance = 10, items = { gold_ring = 1 } } } }
-- a price: all of it or nothing
price = { cash = 200, items = { wood = 3 } }
-- a condition: who may
needs = { job = { police = 2 }, item = 'lockpick', hour = { 22, 5 } }
```

With `skills` in the script a reward may also hold `xp = { fishing = 20 }`, and a condition `skill = { fishing = 3 }`.

## A mission without code

In `modules/missions/config_server.lua`, one line for each step. The card on the screen, the way back, the time limit and the cleaning up are done.

```lua
Config.MissionList.night_shift = {
    title = 'Night shift', text = 'Fetch the van and bring it to me.', seconds = 900, every = 3600, reward = { cash = 600 },
    steps = {
        { vehicle = 'mule', type = 'automobile', at = vector4(1205.0, -3100.0, 5.9, 90.0), text = 'Get into the van' },
        { clear = { vector4(1190.0, -3110.0, 5.9, 0.0) }, model = 's_m_y_blackops_01', weapon = 'WEAPON_PISTOL', text = 'Stop the guards' },
        { go = vector3(2403.5, 3127.9, 48.2), radius = 8.0, drive = true, text = 'Bring the van to Otis' },
    },
}
```

Survival is one step: `{ waves = { vector4(...), vector4(...) }, sets = { 3, 5, 8 }, weapon = 'WEAPON_BAT' }` sends 3, 5 and 8 attackers from those places. The head of the file names all kinds of steps.

Then add `'night_shift'` to the list of a giver in `modules/missions/config.lua`. Coordinates come from the game or from `fivemforge vanilla at <x> <y>`, which knows the ground.

## Connect your own code

Your server file goes below the modules in `fxmanifest.lua`. These are the calls:

| Call (server) | Does |
|---|---|
| `Activity.done(src, 'cooking', 1)` | tells skills, daily tasks and statistics what a player did |
| `Reward.give(src, reward, 'cooking')`, `Reward.take(src, price, 'cooking')` | gives or takes money and items: all or nothing |
| `Can.check(src, needs)` | `true`, or `false` and the reason as a text |
| `Cooldown.start('oven:' .. charId, 600)`, `Cooldown.left('oven:' .. charId)` | waits that survive a restart |
| `Work.run(src, { seconds = 5, label = 'Cooking', coords = place, distance = 3.0 })` | bar and animation; `true` when it was finished at that place |
| `Minigame.play(src, 'wires', 2)` | `true` when the player won |
| `Menu.show(src, { title = 'Oven', rows = { { id = 'cake', title = 'Cake', button = 'Bake' } } }, fn)` | a window; `fn(src, id)` runs when a row is chosen |
| `Objective.show(src, { title = 'Baker', text = 'Bring the cake' })` | the card with the task |
| `Missions.start(src, 'night_shift')` | starts a mission |
| `People.on('oven', fn)` | a word of your own for an answer of a person |

`Work.run` and `Minigame.play` wait for the player: call them in an event handler, take the price before and give the reward after.

## Rules

- One script has one page. All modules with a window share it. A script with a page of its own cannot take them: make a second script, and reach it through exports.
- `minigame` (the bar of ox_lib) and `minigames` (the page with eight) do the same job: take one. The answer of the forge says so before it writes.
- The framework is remembered in `.fivemforge.json`: `add` uses it without being told. Do not delete that file. No framework on the server: `--set framework=standalone`.

## Look, update, take out

```
fivemforge recipe --in harbour                      what is inside, which files you changed, what is newer
fivemforge recipe --in harbour --upgrade            takes the new versions; files you changed stay, with the difference shown
fivemforge recipe skills --in harbour --remove      takes one out; saved data stays
```

Whether a place can be reached, how a fight feels and whether an animation fits is seen in the game only.
