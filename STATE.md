# State

Version: **0.18.0**. Updated 2026-12-29. Results of the last full test run: `QUALITY.md`.

In this release: one batch manifest per multi-file push, best-route and shared-server authority guidance, and faster panel path matching. `server push` (dry-run, `--test`, upload, undo) and `server mailbox push`/`plan_push` return one `manifest` for the whole batch (`format` `fivemforge-push-manifest/1`, `id`, `sha256` over the complete sorted batch, `root`/`target_root`, `count`, `total_bytes`, `paths`, `files` `{path, remote, size, sha256}`, `summary`); default display lists clip to at most eight entries with `not_shown`, `--full` shows all. `guide team-server` has "One manifest for a multi-file push" and `guide existing-server`, `guide server`, the skill and the `team-server` intent say panel `files/write` loops or other single-file uploads build one manifest first, verify every file against it and report one summary. `awareness.protocol`, the guides, skill and intent say to use whichever available route is best, inspect/sync a shared live server first, ask before overwriting or assuming and never treat the local copy as automatically authoritative. Panel activity path matching uses a single candidate index pass with an exhaustive test in `tests/test_panel_matching.py`.

What it is for: give an AI agent every tool and fact it needs to make or edit anything for FiveM, easy to use, without filling its context. Say what a check is: the simulator, the headless browser and reading files back are not the game.

## Where it stands

| Part | State |
|---|---|
| Foundation: CLI, parser, simulator, converter, Blender runner, `check`, `new`, `plan`, `guide` | done; genuine ESX, QBCore and Qbox boot in the simulator |
| Look-ups, rules, `surface`, `audit`, templates, `add`, `survey` | done |
| Assets: maps and interiors (new ones and changes to existing ones), vehicles, clothing, character creation (`ped from`, `ped head`, `ped compose`), weapons, audio (`audio car`, `audio engine` parts, `podcast` template) | done; previews and pictures looked at, never seen in the game |
| Servers: create, start, update, back up, database, `live`, `real`, `probe`, `devcopy`, `deploy-plan`, `push`, `sync`, `connect`/`connections`/`disconnect`, `mailbox` | done; `server mailbox` live push (changed and new files) verified on a rented host; `server sync` and saved SFTP connections rehearsed against the local `sftp-server`; the panel activity feed and signed-URL download path tested with mocked panel answers only, never against a live panel; no run of stopped-server `push` against a rented host and no local `server start` with a licence key |
| Sounds and animations for roleplay | done; measured, read back and drawn. Nobody has judged a sound by ear, no animation was played in the game |
| Graphics, optimization, model LODs | done; the look of a grade was computed, never seen in the game |
| Audit of 0.2.0 to 0.5.0 | done; repairs with tests, listed in `CHANGELOG.md` 0.5.0 and 0.5.1 (shader names, draw masks: compared with the game's files; `asset lod`: run on 832 of its models, everything but the new levels came back the same) |
| Acceptance: five fresh agents with real jobs and a critic, then interior, car, clothing, weapon, prop and map once more from nothing | done; about 100 findings, most repaired with a test |

## Release

0.18.0: tag `v0.18.0` on `8e45fc7`, CI run 52454929566, CodeQL 52454929459, release run 52457013552, zip SHA-256 `9ac2a91e2d628503448ad44a0e036f60b6a39bcdbfd9c8cad8b6b5c6c5e17f69` (9,450,526 bytes). Published zip downloaded, SHA-256 verified, file list compared with the tag (1520 files, no extra or missing), version 0.18.0, no `__pycache__`. Local offline gate 1,623 tests, 0 skipped, 0 failed; CI-minimal home 1,623 tests, 271 skipped, 0 failed; stranger unpack with a space in its path: 0.18.0, new script, check and 6/6 sim tests from another folder. Installed on this PC with `Install.ps1`: launcher 0.18.0, the .claude and .agents skill copies, Hermes' own skills folder and the code profile copy all match the source, `doctor --full` clean.

0.17.0: tag `v0.17.0` on `f70adfe`, CI run 52422404048, CodeQL 52422403941, release run 52424646502, zip SHA-256 `9b3272b8eef652859e4077b50daa75c7e313b93fba39520da30fac840d1207ed`. Published zip downloaded, SHA-256 verified, file list compared with the tag (1519 files, no extra or missing), version 0.17.0, no `__pycache__`. Local gate 1,618 tests, 0 skipped, 0 failed; CI-minimal home 1,618 tests, 271 skipped, 0 failed; stranger unpack with a space in its path: 0.17.0, new script, check and 6/6 sim tests from another folder. Installed on this PC with `Install.ps1`: launcher 0.17.0, the .claude and .agents skill copies match, the skill also installed into Hermes' own skills folder and the code profile copy matches, `doctor --full` clean.

0.16.0: tag `v0.16.0` on `5bc3076`, CI run 52395196569, CodeQL 52395196510, release run 52397770358, zip SHA-256 `70081b73ccd1fb241aadc8a4a7d516a34a6b41d5ea6587eceae8f333f818859c`. Published zip downloaded, SHA-256 verified, file list compared with the tag (1518 files, no extra or missing), version 0.16.0, no `__pycache__`. Installed on this PC with `Install.ps1`: launcher 0.16.0, the .claude and .agents skill copies match, the skill also installed into Hermes' own skills folder and the code profile copy matches, `doctor --full` clean.

0.15.1: tag `v0.15.1` on `d774136`, CI run 52257070499, CodeQL 52257070496, release run 52259836269, zip SHA-256 `6b562a38ec0770d3d7791f537c3834df0601c79a3bca49638da9954816aa6cc5`. Published zip downloaded, SHA-256 verified, contents compared with the tag (1516 files). Installed on this PC with `Install.ps1`: launcher 0.15.1, the .claude and .agents skill copies match, the skill also installed into Hermes' own skills folder and the code profile copy matches, `doctor --full` clean.

0.15.0: tag `v0.15.0` on `f952a66`, CI run 52239864093, CodeQL 52239864218, release run 52242073075, zip SHA-256 `f1fbfb16547f33767d3fb3de66f1efcf3c1961c8941adec4569adca0ac8ff276`. Published zip downloaded, SHA-256 verified, contents compared with the tag (1516 files). Installed on this PC with `Install.ps1`: launcher 0.15.0, the .claude and .agents skill copies match, the skill also installed into Hermes' own skills folder, the Hermes code profile skill synced, `doctor --full` clean.

0.14.2: tag `v0.14.2` on `b006278`, CI run 52219597655, CodeQL 52219597683, release run 52221420085, zip SHA-256 `a8b0430f91da500b398e02abeb0e5f922cd08eb32568e8e55aee9b0feb3ac98a`. Published zip downloaded, SHA-256 verified, contents compared with the tag (1512 files). Installed on this PC with `Install.ps1`: launcher 0.14.2, the .claude and .agents skill copies match, the skill also installed into Hermes' own skills folder, the Hermes code profile skill synced, `doctor --full` clean.

0.14.1: tag `v0.14.1` on `d3f699c`, CI run 52203207929, CodeQL 52203207928, release run 52205212384, zip SHA-256 `92b2c98b0018b957c16edb2965e640ce7a5cd14eb04f86d3995e5721266d9b5f`. Published zip downloaded, SHA-256 verified, contents compared with the tag (1512 files). Installed on this PC with `Install.ps1`: launcher 0.14.1, the .claude and .agents skill copies match, the skill also installed into Hermes' own skills folder, the Hermes code profile skill synced, `doctor --full` clean.

0.14.0: tag `v0.14.0` on `3886f0a`, CI run 52177973268, CodeQL 52177973282, release run 52180117735, zip SHA-256 `218b64e3b5533874c4b9e43b7b26ef600f441037fda54cf36c9b59e4ca72009b`. Published zip downloaded, SHA-256 verified, contents compared with the tag (1512 files). Installed on this PC with `Install.ps1`: launcher 0.14.0, both skill copies match, the Hermes code profile skill synced, `doctor --full` clean.
0.13.0: tag `v0.13.0` on `c21759b`, CI run 52154260211, CodeQL 52154260204, release run 52156894990, zip SHA-256 `8eaacb52d6be1472d58e8e8982c450832a5743f35cfa4d2b202258f05e258cb0`. Published zip downloaded, SHA-256 verified, contents compared with the tag (1498 files).

0.12.0: tag `v0.12.0` on `5fd970f`, CI run 52085076401, CodeQL 52085076750, release run 52086855873, zip SHA-256 `5ddd7d3a629da6feb718cd50ec3e8a6b0c5bb4880e56100d46f74c78ab0bea85`. Published zip downloaded, SHA-256 verified, contents compared with the tag (1486 files).

0.11.0: tag `v0.11.0` on `8dc118f`, CI run 52062857715, CodeQL 52062857836, release run 52064309076, zip SHA-256 `6e75b89ac4ba55eaa0bf26dee3bad84d400378f9a1ba2063074260e74dee9196`. Published zip downloaded, SHA-256 verified, contents compared with the tag.

0.10.0: tag `v0.10.0` on `773e676`, CI run 52050541709, CodeQL 52050541783, release run 52052152716, zip SHA-256 `52c3c4a1396db5398de6fd696fdf3791a94e2dcf3292c76ed3947a27e526c8f5`. Published zip downloaded, SHA-256 verified, contents compared with the tag.

0.9.1: tag `v0.9.1` on `9d9b377`, CI run 52044288213, CodeQL 52044288138, release run 52045772933, zip SHA-256 `efd5d323d466a3b0af4a641c15ef1d6b52a3205c09edd6b6eb1a4d3cfff56c60`. Published zip downloaded, SHA-256 verified, contents compared with the tag.

0.9.0: tag `v0.9.0` on `d3e7f37`, CI run 52039399330, CodeQL 52039399345, release run 52040888898, zip SHA-256 `250bbb2c1c59f7083e703cef91c81fd4d4f005137d942bffee24d22078f2b6fb`. Published zip downloaded, SHA-256 verified, contents compared with the tag.

0.8.0: tag `v0.8.0` on `5a25faf`, CI run 52033469385, CodeQL 52033469376, release run 52035116511, zip SHA-256 `5d1e5feb8e285aa810d2646b1cc6c4adcd1258b06b0dc7f264591c9c2faa373d`. Published zip downloaded, SHA-256 verified, contents compared with the tag.

0.7.0: tag `v0.7.0` on `89c78be`, CI run 52009033488, CodeQL 52009033445, release run 52010593215, zip SHA-256 `b364037b504b444ad4218e143f6912249dd5b50b333e620758bbd3909f05a4c5`. Published zip downloaded, SHA-256 verified, contents compared with the tag.

0.6.0: tag `v0.6.0` on `9ea6f54`, CI run 51982461294, CodeQL 51982461380, release run 51983982357, zip SHA-256 `5156252bb93f1b29d14879338cc026e9ad945bf6e09a5497b4b1eababc647c4f`. Published zip downloaded, SHA-256 verified, contents compared with the tag.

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
