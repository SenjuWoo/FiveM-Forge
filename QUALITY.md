# Quality assessment

How good the current version is, scored from things that were run or looked at. Nothing here was loaded in a real game client, and no server ran with a licence key.

Version: 0.18.0
Commit: the one tag `v0.18.0` points to
Date: 2026-12-29
Assessor: verified the 0.18.0 batch push manifests (one `manifest` per upload: root, paths, sizes, sha256, one summary, clipped display at eight entries with `--full`), best-route and shared-server authority guidance, and the one-pass panel path matching with `tests/test_panel_matching.py` (4 tests), `tests/test_ship_to_server.py` (29), `tests/test_mailbox.py` (12), `tests/test_panel_activity.py` (34), `test_plan`, `test_guide_code`, `test_agent_contract` and `test_repo_hygiene`. Manifest output is checked on dry-run and local rehearsal; panel matching is checked against an exhaustive oracle. Full local offline gate: 1,623 tests, 0 skipped, 0 failed; CI-minimal home gate: 1,623 tests, 271 skipped, 0 failed.
Verdict: usable-with-gaps
Bar: what an experienced FiveM developer has at hand: the official docs, the framework sources, CodeWalker and Sollumz, a test server with two clients

| Dimension | Score | Evidence |
|---|---|---|
| Look-ups and facts | 4 | compare: the critic held 14 guides against the live official pages; platform facts agreed, the statements that did not were corrected and marked |
| Finding the way (`plan`) | 3 | run: long requests with several parts come apart right (42 of 42 leads, 30 of 30 parts, on requests used for tuning); `plan_eval.json` scores 367/384 first, 382/384 top-4 (`short` 251/253 first, 253/253 top-4), 0 uncovered; acceptance and held-out paraphrases pass, with close-match uncertainty notes when alternatives are close |
| Scripts, templates, simulator | 4 | run: a fishing job from nothing passes its 57 tests on four frameworks; six rules broken on purpose turned six tests red |
| Finding holes in foreign code | 3 | compare: 217 errors on a large unknown framework, all right; careful readers still find about as many again that need the meaning of a game rule |
| Own framework and whole servers | 3 | run: a server with characters, jobs, bank, garage, radio and whitelist was built, checked, backed up and restored; the genuine FXServer read its files, without players |
| Maps and interiors | 4 | seen: `vanilla view`, `vanilla building` and `vanilla preview` at real places, with textures, terrain and trees; interiors of several authors through portal, object and free cameras; run: `map refs` over a real server (about 1,100 places in its scripts), `map edit` warnings on four finished interiors as a measure of noise; never walked through in the game |
| Vehicles, clothing, weapons, sounds | 4 | seen: two cars, a hoodie on both bodies, a melee weapon and five sounds, opened as pictures and read back; `clothing id --server` + `clothing catalog` split-meta resolution and PNG contact sheets verified visually; `ped view` (packed + streamed peds) and `vanilla preview` (vehicles + `WEAPON_PISTOL`) verified visually after fixing HUD label depth (`z=-0.10`) and weapon camera distance; `ped from`, `ped head` and `ped compose` with and without `--bake` run for both genders, their preview sheets and `ped view` of the baked peds opened and looked at, `apply.lua` played in the simulator, and the built resources read back with `ped check` (0 findings); fit, sirens and damage never seen in the game |
| Making sounds and animations | 3 | run: sound effects, voices and lines from two local models, each measured for its blows, length and hum; the synthesizer for the ready names; seen: the drawings of the 30 ready animations, and none has a joint bent too far or a hand that does not reach; run: the emotes and the scene template in the simulator, with two scenes near each other; `audio engine` with the optional turbo, induction, gears, dump, pops, startup and shutdown parts read back and clean in `audio check` and `check`; `audio car` lookups and near-name matches; the `podcast` template's 7 simulator specs and 46-step browser scenario pass and its screenshots were looked at. An independent check failed twice, with 13 groups of faults and then ten more; all are repaired with tests, a third check was not made. **Nobody has listened to a sound, no engine part was heard in the game, and no animation was played in the game** |
| Agent contract | 4 | run: `test_agent_contract` (27/27) and `test_capability_schema` (7/7) green on all 54 commands; parser-backed option shapes, nested `capabilities <command> <action>`, CLI `--offset`/`--limit` and structured MCP paging verified |
| Graphics and optimization | 3 | run: every preset passes `graphics check` and its specs, names and ranges come from the files of the game; `optimize` graded scripts, pages and packs of a real server; `asset lod` read back with materials and collision. How a grade looks was computed, never seen in the game |
| Server uploads and clones | 3 | run: `server mailbox` live push (changed and new files) verified on a rented host; `server push` against the OpenSSH SFTP server on one PC, with edits by others, deleted files and bracketed folders; `server connect`/`connections` and `server sync` (classification, clean merge, conflict markers, backup, server copies, saved-connection CLI) rehearsed against the local `sftp-server`; the panel activity feed, cursor, fallback, panel-only full scans, coverage of ignored packs, signed-URL file source and awareness state probe exercised with mocked panel answers, never against a rented panel; SFTP inventory parser unit-tested with a fake session, not against a remote host; `devcopy` and `deploy-plan` on a copy of a real server. Stopped-server `server push` and `sync` never run against a rented host |
| Tests | 4 | run: `python tests/run_tests.py --offline` on 0.17.0: 1,618 tests, 0 skipped, 0 failed; once more with only what CI sets up (1,618 tests, 271 skipped, 0 failed); `forge_mcp.py --check` green |

Scores: 1 broken, 2 works in part, 3 works with clear gaps, 4 good with small gaps, 5 matches the bar.

## Weakest points

- Nothing has been seen in a real game client: how clothes fit in motion, glow, sirens, collisions while running, how a car feels, how a generated ped deforms when it walks.
- The optional engine sound parts (turbo, induction, gears, dump, pops, startup, shutdown) were written and read back but never heard in the game, and the podcast page ran only in headless Chromium, not in FiveM's own page engine.
- `plan` picks the wrong first route for about four of ten short requests it was not tuned on. `also_fits` and `search` are the way out.
- No rule names a hole that needs the meaning of a job, a place or a role. `surface` lists the way, a person or an agent has to judge it.
- The panel activity, panel-only full scan, coverage, awareness state probe and signed file download paths were exercised only with mocked panel responses; pagination, key rejection and signed file downloads against a live Pterodactyl/Pelican panel were not run by this checkout. The SFTP inventory walk was unit-tested with a fake session only; it stays unknown and warns when the local SFTP client gives no listing.

## Not checked

- The game client, a server with a licence key and real players, macOS.
- A live Pterodactyl/Pelican panel's activity feed, `files/list` full scan and signed file downloads against a populated FiveM server (the 0.17.0 panel work is mocked only), and an SFTP inventory walk against a real remote SFTP host.
- A ped built by `ped from`, `ped head` or `ped compose --bake` loading, animating and blending its face in the game; its previews are still pictures and posed draws.
- Turbo, blow-off valve, exhaust pops, induction, gear, startup and shutdown sounds of `audio engine` in the game, and the `podcast` page inside FiveM's CEF.
- How the sounds of the models and of the synthesizer sound to a person, and how the ready animations look on a moving ped.
- Interiors changed with `map edit` and `asset script` were read back, checked and drawn, not walked through. That a changed ytyp runs beside escrowed models was not tried.
- The editor typings that `setup editor` installs were not tried in an editor.

## Next to raise the score

- One evening with a licence key and two game clients, using `probe` and `live` on the five deliveries of the acceptance round.
