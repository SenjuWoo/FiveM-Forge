# State

Version: **0.1.0**. Updated 2026-12-25. Results of the last full test run: `QUALITY.md`.

What it is for: give an AI agent every tool and fact it needs to make or edit anything for FiveM, easy to use, without filling its context. Say what a check is: the simulator, the headless browser and reading files back are not the game.

## Where it stands

| Part | State |
|---|---|
| Foundation: CLI, parser, simulator, converter, Blender runner, `check`, `new`, `plan`, `guide` | done; genuine ESX, QBCore and Qbox boot in the simulator |
| Look-ups, rules, `surface`, `audit`, templates, `add`, `survey` | done |
| Assets: maps and interiors (new ones and changes to existing ones), vehicles, clothing, weapons, audio | done; read back and looked at as pictures, never seen in the game |
| Servers: create, start, update, back up, database, `live`, `real`, `probe` | done; no run with a licence key and players |
| Acceptance: five fresh agents with real jobs and a critic, then interior, car, clothing, weapon, prop and map once more from nothing | done; about 100 findings, most repaired with a test |

## Resume here

1. `PLAN.md` holds what is open, `DECISIONS.md` why things are as they are.
2. Tests: `python tests/run_tests.py --offline` runs with what is set up; `docs/RELEASE.md` has the release steps.

## Map

`docs/ARCHITECTURE.md` has the layout and the contracts, `DECISIONS.md` the reasons, `docs/RELEASE.md` the release steps. Tools and caches live in `.forge/` (not in git).

## Known limits

- Static rules find about half of what careful readers found in the unknown framework. The rest needs the meaning of a job, a place or a role: `surface` lists those ways, the guides say what to ask.
- Nothing was loaded in a real game client. Assets are built, converted and read back; scripts run in the simulator.
- No server ran with a licence key: that needs the owner's key.
- ND_Core at the pinned commit throws on an empty database: its release lacks the groups file it reads (`fivemforge explain` knows the message).
