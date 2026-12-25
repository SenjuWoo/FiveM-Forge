# {{title}}

Two ways to change traffic and pedestrians, both on the client:

- `config.lua` switches off models, scenarios and parked cars. No file of the game is needed, `ensure {{name}}` applies it.
- `population.json` changes the game's own lists. `fivemforge population build .` reads them from your GTA V Legacy and writes the changed copies into this folder, with their lines in `fxmanifest.lua`. Delete those lines and files to go back.

| Part of population.json | Does |
|---|---|
| `vehicles`, `peds` | `add` models to a group, or `remove` them everywhere. Name a model twice to see it more often |
| `schedules` | `peds`, `cars`, `parked`, `scenario`, `police_cars`, `police_peds`: a number, `"50%"`, or 12 numbers, one per two hours from midnight on. `groups`: percent. `from` makes a new schedule out of an existing one |
| `zones` | which schedule a zone uses |
| `points` | places where somebody smokes, sits or parks: `{"type": "WORLD_HUMAN_SMOKING", "at": [x, y, z, heading], "from": 8, "to": 22}`. Legacy only |

`fivemforge population info <zone, group or model>` shows what the game has. After a build players reconnect.
