# {{title}}

Health, armour, hunger, thirst, stress, air under water, voice range, compass, street name and a speedometer with gear, revs, fuel and warnings for engine and belt; job, money and the number of the player.
Seven looks: `fivemforge ui wear glass --into <this folder>` changes it later, `fivemforge ui <this folder> --look all --size 1920x1080` shows them all.

Every player decides what to see: always, only when it matters, or never. They move the parts with the mouse, the arrow keys or a controller, and choose size, unit, language and less motion. It is kept on their PC.

## Needs

Nothing. Hunger, thirst and stress come by themselves from ESX (`esx_status`), QBCore, Qbox and ox_core, job and money from ESX, QBCore and Qbox. The voice range comes from `pma-voice`.

## Install

1. Put the folder into `resources`, and `ensure {{name}}` after your framework into `server.cfg`.
2. Stop the HUD you have now: two of them draw over each other.

## Use

| | |
|---|---|
| `/{{ident}}` | settings |
| `/{{ident}}_hide` | hide the HUD, for pictures and films |
| `exports['{{name}}']:show(false)` | hide it from a script, for a cutscene; `true` brings it back |
| `exports['{{name}}']:set('hunger', 80)` | a value from your own script: `hunger`, `thirst`, `stress` in percent, `cash`, `bank`, `job`, `grade`; `nil` removes it |
| `exports['{{name}}']:set('belt', false)` | for your belt script: shows the warning in a car, `true` takes it away |

All of these work on the client.

## Settings

| Setting in `config/client.lua` | What it does |
|---|---|
| `Config.Show` | what a player sees until they change it |
| `Config.Map` | the minimap: always, only in vehicles, or never |
| `Config.HideGameBars` | hides the health and armour bars, street and area names of the game |
| `Config.Fuel` | where the fuel comes from, if your fuel script does not use the game's own fuel level |
| `Config.Accent` | one colour of your own instead of the one of the look |
| `Config.Locale` | the language until a player chooses one; another language is one more file in `locales/` |

Colours and fonts are at the top of `web/kit/look.css`, the shape of the speedometer and the needs is in `web/kit/hud.css`, places and sizes in `web/hud.css`.

## How it stays cheap

One loop reads the game ten times a second, slow things once a second. The page gets a message only when a number that is shown has changed.
