# State

Version: **0.5.1**. Updated 2026-12-26. Results of the last full test run: `QUALITY.md`.

## Local work after 0.5.1

Base `a5bd09d`, published tag `v0.5.1` at `27c3b4a`. Two new features are local and unreleased. Use the working tree. Older scratch overlays are superseded.

- `fivemforge context . shop:buy --exact` traces literal event, export, callback and NUI links. `--resource my_shop` scopes the read. See `guide context`. Tests for plan, routes, context and repository hygiene passed 52/52. Dynamic names and cross-file JS helpers still need inspection.
- `fivemforge live place prop_roadcone02a` previews props in a development client. Enter confirms and Backspace cancels. `live place list --out scene.json` exports. See `guide live-testing`. Tests for placement, live, plan and ped catalog passed 48/48. Both editions passed resource checks. Actual in-game controls, overlay and ground placement are unverified.
- Before release, review the complete integrated diff, run the full suite and CLI checks, update version, changelog and quality evidence, then follow `docs/RELEASE.md`. No publication of these additions yet.

What it is for: give an AI agent every tool and fact it needs to make or edit anything for FiveM, easy to use, without filling its context. Say what a check is: the simulator, the headless browser and reading files back are not the game.

## Where it stands

| Part | State |
|---|---|
| Foundation: CLI, parser, simulator, converter, Blender runner, `check`, `new`, `plan`, `guide` | done; genuine ESX, QBCore and Qbox boot in the simulator |
| Look-ups, rules, `surface`, `audit`, templates, `add`, `survey` | done |
| Assets: maps and interiors (new ones and changes to existing ones), vehicles, clothing, weapons, audio | done; read back and looked at as pictures, never seen in the game |
| Servers: create, start, update, back up, database, `live`, `real`, `probe`, `devcopy`, `deploy-plan`, `push` | done; no run with a licence key and players, `push` never against a rented host |
| Graphics, optimization, model LODs | done; the look of a grade was computed, never seen in the game |
| Audit of 0.2.0 to 0.5.0 | done; repairs with tests, listed in `CHANGELOG.md` 0.5.0 and 0.5.1 (shader names, draw masks: compared with the game's files; `asset lod`: run on 832 of its models, everything but the new levels came back the same) |
| Acceptance: five fresh agents with real jobs and a critic, then interior, car, clothing, weapon, prop and map once more from nothing | done; about 100 findings, most repaired with a test |

## Release

0.5.1: tag `v0.5.1` on `27c3b4a`, CI run 51965195607, CodeQL 51965195714, release run 51966859943, zip SHA-256 `b2b39efea9fcc99443bc5d70ec1844a085b7b67f47a64e3250d3b42bd886ba49`. Published zip downloaded, SHA-256 verified, contents compared with the tag.

0.5.0: tag `v0.5.0` on `10595f1`, CI run 51939194345, CodeQL 51939194326, release run 51940830836, zip SHA-256 `b2039ddea5c081352b4ce6affb23c45524914a05ad8f7d1cb2008ae0e95ada0f`. Published zip downloaded, SHA-256 verified, contents compared with the tag.

0.4.0: tag `v0.4.0` on `7306595`, CI run 51914604903, CodeQL 51914604926, release run 51915940085, zip SHA-256 `090bd1e5e18da43f8a3bf41314346f0cec52ba7c869aa673064c772cc1ac5735`. Published zip downloaded and SHA-256 verified.

0.3.0: tag `v0.3.0` on `fb7eacb`, CI run 51906327034, CodeQL 51906327022, release run 51907530656, zip SHA-256 `1cd55cfd2a271227519a31d5d65a4c7fe5c92a87b31820aed08be259af48253f`. Published zip downloaded and SHA-256 verified.

0.2.0: tag `v0.2.0` on `a6528cb`, CI run 51902096089, CodeQL 51902096146, release run 51903529936, zip SHA-256 `18db587b7c3ff14ed4f634b99cc2cce25af823d588434e345926269fe0ea892c`. Published zip downloaded and SHA-256 verified.

0.1.1 is the first release: tag `v0.1.1` on `2033264`, CI run 51876924975, CodeQL 51876925016, release run 51878518261, zip SHA-256 `abc6d2cde5afc2df5d3c9281ca8209b3d9c6cb56c8117d2cff22f22672b265e9`. The published zip was downloaded, checked, installed and used (setup, `new shop`, `check`, `test`). 0.1.0 is only a tag without a release. The social preview picture (`docs/presentation/social-preview.jpg`) can only be set by hand in the repository settings.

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
