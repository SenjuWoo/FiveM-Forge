# Quality assessment

How good the current version is, scored from things that were run or looked at. Nothing here was loaded in a real game client, and no server ran with a licence key.

Version: 0.5.0
Commit: pending (updated after full gate)
Date: 2026-12-26
Assessor: release gate run on 0.5.0 additions (server-side graphics/HDR/grading, asset lod, optimize scorecard, perf/graphics lint, Qbox v1.25.0, map view camera fixes)
Verdict: usable-with-gaps
Bar: what an experienced FiveM developer has at hand: the official docs, the framework sources, CodeWalker and Sollumz, a test server with two clients

| Dimension | Score | Evidence |
|---|---|---|
| Look-ups and facts | 4 | compare: the critic held 14 guides against the live official pages; platform facts agreed, the statements that did not were corrected and marked |
| Finding the way (`plan`) | 3 | run: long requests with several parts now come apart right (42 of 42 leads, 30 of 30 parts, on requests used for tuning); of 40 short requests never used for tuning the first route is right in 20, and the right one is somewhere in the answer in 36 |
| Scripts, templates, simulator | 4 | run: a fishing job from nothing passes its 57 tests on four frameworks; six rules broken on purpose turned six tests red |
| Finding holes in foreign code | 3 | compare: 217 errors on a large unknown framework, all right; careful readers still find about as many again that need the meaning of a game rule |
| Own framework and whole servers | 3 | run: a server with characters, jobs, bank, garage, radio and whitelist was built, checked, backed up and restored; the genuine FXServer read its files, without players |
| Maps and interiors | 4 | seen: real GTA V Legacy `vanilla building`, `vanilla view` (street N/S/E/W, overview, top ortho, two-pass labeled site plan with neutral grey fallback for missing shared textures) and `vanilla preview` (+Y forward arrow contact sheet); run: `map info`/`view` `--interior`/`--annotate`/`--refs`/`--camera`/`--portal`/`--object`, `map edit` placement checks, `map refs`, `map atlas`, `.ymt` clash detection and auto-vanilla `map merge` |
| Vehicles, clothing, weapons, sounds | 4 | seen: two cars, a hoodie on both bodies, a melee weapon and five sounds, opened as pictures and read back; `clothing id --server` + `clothing catalog` split-meta resolution and PNG contact sheets verified visually; `ped view` (packed + streamed peds) and `vanilla preview` (vehicles + `WEAPON_PISTOL`) verified visually after fixing HUD label depth (`z=-0.10`) and weapon camera distance; fit, sirens and damage never seen in the game |
| Agent contract | 4 | run: about 1,100 calls of five strangers, one JSON document each, errors with the next command; `test_agent_contract` (27/27) green on all 50 commands including `ped find/view/scan`, `catalog peds/blips/emotes`, `live attach/ped`; a few answers were longer than they should be |
| Tests | 4 | run: offline full suite on 0.4.0: 1235 tests, 0 skipped, 1 transient parallel rerun in `test_assets` (`test_count` -> `test_assets` 46/46 green); empty-`FIVEM_FORGE_HOME` check green on `test_lessons_040`, `test_ped_catalog`, `test_catalog`; `forge_mcp.py --check` green (50 commands, version 0.4.0) |

Scores: 1 broken, 2 works in part, 3 works with clear gaps, 4 good with small gaps, 5 matches the bar.

## Weakest points

- Nothing has been seen in a real game client: how clothes fit in motion, glow, sirens, collisions while running, how a car feels.
- `plan` picks the wrong first route for about half of the short requests it was not tuned on. `also_fits` and `search` are the way out.
- No rule names a hole that needs the meaning of a job, a place or a role. `surface` lists the way, a person or an agent has to judge it.

## Not checked

- The game client, a server with a licence key and real players, macOS.
- Interiors changed with `map edit` and `asset script` were read back, checked and drawn, not walked through. That a changed ytyp runs beside escrowed models was not tried.
- The editor typings that `setup editor` installs were not tried in an editor.

## Next to raise the score

- One evening with a licence key and two game clients, using `probe` and `live` on the five deliveries of the acceptance round.
