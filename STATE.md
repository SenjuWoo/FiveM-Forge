# State

Version: **2.6.0**. Updated 2027-01-02. Results of the last full test run: `QUALITY.md`. What changed: `CHANGELOG.md`. Open work: `PLAN.md`.

What it is for: give a person who does not program, and the AI that helps them, every tool and fact to make or change anything for FiveM, easy to use, without filling the context. Say what a check is: the simulator, the headless browser
and reading files back are not the game.

## Where it stands

| Part | State |
|---|---|
| Foundation: command line, parser, simulator, converter, Blender runner, `check`, `new`, `plan`, `next`, `guide`, `atlas`, `find` | done; genuine ESX, QBCore and Qbox boot in the simulator |
| Scripts out of parts, frameworks of one's own, pages, phone apps and games | done; run in the simulator and in the browser of the game |
| Maps and interiors, walk-in and instanced, doors into buildings of the game, from a model or from one line | done; read back, checked and drawn, not walked through in the game |
| `preflight`: which test a change needs, the local test server, the result kept for these files | done; the whole way ran with a stand-in for the server, the questions in the simulator, not yet with a person in the game |
| Vehicles, clothing, characters, weapons, props, animations, sounds, radio stations | done; read back, measured and drawn, not judged in the game |
| Servers: create, start, dev loop, upload and way back, sync with others, crash reader, policy, economy | done; uploads run on a rented host |
| MCP server, plugin, installer for an empty PC | done; PyPI and the MCP registry are prepared and not published |

## Release

2.6.0, 2027-01-02: commit `41f8542`, CI, CodeQL and the release run green (macOS was not waited for), no open alerts, `fivem-forge-v2.6.0.zip` SHA-256 `b49b04cd5983a91d1156786c0c84803b815338b79cabd365b988fb1370dce433`, downloaded and compared. Installed as a stranger with Python there (`docs/RELEASE.md` step 5; not with an empty PATH). `main` is protected: nobody can force a push or delete it, and changes of others need a pull request with green `ci` and CodeQL; the owner of the repository may still push directly. A rewrite of the history needs the rule "main: no force push, no deletion" switched off for that moment. The history was written again on 2026-12-29: commits and digests of 0.14.1 to 0.18.0 in older notes no longer exist.

## Known and left alone

- `tests/quality.json` lists what is still larger than the limits of the code; the list only gets shorter.
- `map view --world` needs about 6 GB of free memory for Blender.
- Not seen in the game yet: of 2.6.0 `live quit`, going from a live server to a test server without a restart of FiveM, the join link, the ped of `probe`; a car with the look of 2.5.0, the questions of `preflight`; of 2.4.0 a ped with the repaired head, the new shine of clothes, a car thinned by the forge.
- Everything that needs a game client: `fivemforge probe golden` is ready for a person.
