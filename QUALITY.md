# Quality assessment

How good the current version is, scored from things that were run or looked at. Nothing here was loaded in a real game client, and no server ran with a licence key.

Version: 0.1.0
Commit: db706a8d729b93d95694bdf732861afcbf2625c7
Date: 2026-12-25
Assessor: claude-opus-5-6 as integrator, from the reports of five fresh agents with real jobs, a claude-fable-5-2 critic, an independent verifier that was cut off by a reboot, and the test runs on the final tree
Verdict: usable-with-gaps
Bar: what an experienced FiveM developer has at hand: the official docs, the framework sources, CodeWalker and Sollumz, a test server with two clients

| Dimension | Score | Evidence |
|---|---|---|
| Look-ups and facts | 4 | compare: the critic held 14 guides against the live official pages; platform facts agreed, the statements that did not were corrected and marked |
| Finding the way (`plan`) | 3 | run: long requests with several parts now come apart right (42 of 42 leads, 30 of 30 parts, on requests used for tuning); of 40 short requests never used for tuning the first route is right in 20, and the right one is somewhere in the answer in 36 |
| Scripts, templates, simulator | 4 | run: a fishing job from nothing passes its 57 tests on four frameworks; six rules broken on purpose turned six tests red |
| Finding holes in foreign code | 3 | compare: 217 errors on a large unknown framework, all right; careful readers still find about as many again that need the meaning of a game rule |
| Own framework and whole servers | 3 | run: a server with characters, jobs, bank, garage, radio and whitelist was built, checked, backed up and restored; the genuine FXServer read its files, without players |
| Maps and interiors | 3 | seen: a four-room bar with stairs, doors and a neon sign, floor tested on 15,024 points; never entered in the game |
| Vehicles, clothing, weapons, sounds | 3 | seen: two cars, a hoodie on both bodies, a melee weapon and five sounds, opened as pictures and read back; fit, sirens and damage never seen in the game |
| Agent contract | 4 | run: about 1,100 calls of five strangers, one JSON document each, errors with the next command; a few answers were longer than they should be |
| Tests | 4 | run: offline on the frozen commit: 1180 tests, 1 skipped (needs `setup gamedata`), 0 failed, exit 0; with only the parts CI installs: 1180 tests, 217 skipped, 0 failed, exit 0. Two timing-dependent checks failed under load before and were repaired |

Scores: 1 broken, 2 works in part, 3 works with clear gaps, 4 good with small gaps, 5 matches the bar.

## Weakest points

- Nothing has been seen in a real game client: how clothes fit in motion, glow, sirens, collisions while running, how a car feels.
- `plan` picks the wrong first route for about half of the short requests it was not tuned on. `also_fits` and `search` are the way out.
- No rule names a hole that needs the meaning of a job, a place or a role. `surface` lists the way, a person or an agent has to judge it.

## Not checked

- The game client, a server with a licence key and real players, Linux, Python 3.10 and 3.13, the installer, the CI run on GitHub.
- The final check of the acceptance repairs is not complete: scripts, servers and rules were rechecked in part, vehicles, clothing and weapons hardly.
- The documents were not held against every command once more after the last repairs.
- The editor typings that `setup editor` installs were not tried in an editor.

## Next to raise the score

- One evening with a licence key and two game clients, using `probe` and `live` on the five deliveries of the acceptance round.
