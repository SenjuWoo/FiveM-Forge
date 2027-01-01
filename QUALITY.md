# Quality assessment

How good the current version is, scored from things that were run or looked at. What the forge makes was not loaded in a real game client; its rules were held against a server that runs.

Version: 2.4.0
Commit: the one tag `v2.4.0` points to
Date: 2027-01-01
Assessor: the whole suite; for 2.4.0 the order of models in 923 files of the game and 24 of its peds written again and read back, and the materials measured in about 190 of them; one car of the game with 75,000 triangles thinned and looked at; neither a repaired ped nor the new shine was seen in the game; 2.3.1 changes texts and one code example only, learned from the logs of six joins on a real server; for 2.3.0 the look before work (tests with a folder as the server, not on a rented host and not watched with a model that works on a team server); for 2.2.0 four small models with real jobs (a fishing job with a menu, a walk-in and an instanced building, a car with a radio station and a phone game, a broken script with a server), and the rules held against a large server that runs
Verdict: usable-with-gaps
Bar: what an experienced FiveM developer has at hand: the official docs, the framework sources, CodeWalker and Sollumz, a test server with two clients

| Dimension | Score | Evidence |
|---|---|---|
| Look-ups and facts | 4 | compare: the critic held 14 guides against the live official pages; platform facts agreed, the statements that did not were corrected and marked |
| Finding the way (`plan`) | 3 | run: four small models had eight jobs: `plan` led six of them the right way at once; the two wrong ones and eight dead ends of single commands are repaired and tested (`tests/test_first_steps.py`) |
| Scripts, templates, simulator | 4 | run: a small model made a fishing job with levels, a dealer and a third place out of parts, 50 tests green; another found ten of the planted faults of a broken script through `check` and proved the repair with tests. compare: five things a real server does and the simulator did not do came out of a live run and are rules now |
| Finding holes in foreign code | 3 | compare: 217 errors on a large unknown framework, all right; careful readers still find about as many again that need the meaning of a game rule |
| Own framework and whole servers | 3 | run: a server with characters, jobs, bank, garage, radio and whitelist was built, checked, backed up and restored; the genuine FXServer read its files, without players |
| Maps and interiors | 4 | seen: a walk-in shop with a back room at a free place of the city and the same as an instance, made by a small model, `check` without findings, pictures looked at; not walked through |
| Vehicles, clothing, weapons, sounds | 4 | seen: two cars, a hoodie on both bodies, a melee weapon and five sounds, opened as pictures and read back; `clothing id --server` + `clothing catalog` split-meta resolution and PNG contact sheets verified visually; `ped view` (packed + streamed peds) and `vanilla preview` (vehicles + `WEAPON_PISTOL`) verified visually after fixing HUD label depth (`z=-0.10`) and weapon camera distance; `ped from`, `ped head` and `ped compose` with and without `--bake` run for both genders, their preview sheets and `ped view` of the baked peds opened and looked at, `apply.lua` played in the simulator, and the built resources read back with `ped check` (0 findings); fit, sirens and damage never seen in the game |
| Making sounds and animations | 3 | run: sound effects, voices and lines from two local models, each measured for its blows, length and hum; the synthesizer for the ready names; seen: the drawings of the 30 ready animations, and none has a joint bent too far or a hand that does not reach; run: the emotes and the scene template in the simulator, with two scenes near each other; `audio engine` with the optional turbo, induction, gears, dump, pops, startup and shutdown parts read back and clean in `audio check` and `check`; `audio car` lookups and near-name matches; the `podcast` template's 7 simulator specs and 46-step browser scenario pass and its screenshots were looked at. An independent check failed twice, with 13 groups of faults and then ten more; all are repaired with tests, a third check was not made. **Nobody has listened to a sound, no engine part was heard in the game, and no animation was played in the game** |
| Agent contract | 4 | run: `test_agent_contract` (27/27) and `test_capability_schema` (7/7) green on all 54 commands; parser-backed option shapes, nested `capabilities <command> <action>`, CLI `--offset`/`--limit` and structured MCP paging verified |
| Graphics and optimization | 3 | run: every preset passes `graphics check` and its specs, names and ranges come from the files of the game; `optimize` graded scripts, pages and packs of a real server; `asset lod` read back with materials and collision. How a grade looks was computed, never seen in the game |
| Server uploads and clones | 3 | run: `server mailbox` live push (changed and new files) verified on a rented host; `server push` against the OpenSSH SFTP server on one PC, with edits by others, deleted files and bracketed folders; `server connect`/`connections` and `server sync` (classification, clean merge, conflict markers, backup, server copies, saved-connection CLI) rehearsed against the local `sftp-server`; the panel activity feed, cursor, fallback, panel-only full scans, coverage of ignored packs, signed-URL file source and awareness state probe exercised with mocked panel answers, never against a rented panel; SFTP inventory parser unit-tested with a fake session, not against a remote host; `devcopy` and `deploy-plan` on a copy of a real server. Stopped-server `server push` and `sync` never run against a rented host |
| Tests | 4 | run: `python tests/run_tests.py --offline`: 2,360 tests, 0 skipped, 0 failed; `forge_mcp.py --check` green; `tests/bench.py` finds 178 of 178 planted bugs and says nothing about 196 correct versions |

Scores: 1 broken, 2 works in part, 3 works with clear gaps, 4 good with small gaps, 5 matches the bar.

## Weakest points

- Nothing has been seen in a real game client: how clothes fit in motion, glow, sirens, collisions while running, how a car feels, how a generated ped deforms when it walks.
- The optional engine sound parts (turbo, induction, gears, dump, pops, startup, shutdown) were written and read back but never heard in the game, and the podcast page ran only in headless Chromium, not in FiveM's own page engine.
- `plan` picks the wrong first route for about four of ten short requests it was not tuned on. `also_fits` and `search` are the way out.
- The list of what pyright still reports was set anew with 2.0 (it grew with the new code by a third, nearly all of it values that may be None and lists handed over as arguments); it only gets shorter from here.
- No rule names a hole that needs the meaning of a job, a place or a role. `surface` lists the way, a person or an agent has to judge it.
- The panel activity, panel-only full scan, coverage, awareness state probe and signed file download paths were exercised only with mocked panel responses; pagination, key rejection and signed file downloads against a live Pterodactyl/Pelican panel were not run by this checkout. The SFTP inventory walk was unit-tested with a fake session only; it stays unknown and warns when the local SFTP client gives no listing.

## Not checked

- The search for changes of other people beside an upload (new in 2.2.0) ran against simulated servers and a local OpenSSH server, not on a rented host with several people at work.
- The game client, a server with a licence key and real players, macOS.
- A live Pterodactyl/Pelican panel's activity feed, `files/list` full scan and signed file downloads against a populated FiveM server (the 0.17.0 panel work is mocked only), and an SFTP inventory walk against a real remote SFTP host.
- A ped built by `ped from`, `ped head` or `ped compose --bake` loading, animating and blending its face in the game; its previews are still pictures and posed draws.
- Turbo, blow-off valve, exhaust pops, induction, gear, startup and shutdown sounds of `audio engine` in the game, and the `podcast` page inside FiveM's CEF.
- How the sounds of the models and of the synthesizer sound to a person, and how the ready animations look on a moving ped.
- Interiors changed with `map edit` and `asset script` were read back, checked and drawn, not walked through. That a changed ytyp runs beside escrowed models was not tried.
- The editor typings that `setup editor` installs were not tried in an editor.

## Next to raise the score

- One evening with a licence key and two game clients, using `probe` and `live` on the five deliveries of the acceptance round.
