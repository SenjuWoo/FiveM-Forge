# Plan

Open work only. What is done stands in `CHANGELOG.md` and in git.

## Now: release 0.7.0

Branch `wip/0.7.0-sounds-motions` (local only). Everything in the changelog of 0.7.0 is built and has tests. Notes and helper scripts for this machine: `.forge/handoff-0.7.0/HANDOFF.md` (not in git).

1. An independent check of the branch found 13 groups of faults (2026-12-26); all are repaired, most with a test. Its second look at the repairs is the last open part.
2. Remove "Unfinished: 0.7.0" from `AGENTS.md`, "In progress" from `STATE.md` and this part; score `QUALITY.md` for 0.7.0.
3. The full gate on the committed tree, then push, CI and release by `docs/RELEASE.md`.

## Other open work

| # | Package | Files | State |
|---|---|---|---|
| N | Test on a real server with a licence key and two game clients | `server`, `live`, `probe` | pending: needs a person with key and game |
| P | `plan` on short requests it was not tuned on: about six of ten of 30 new ones found the right route first (2026-12-26, then added to the tests; measure with new ones) | `knowledge/intents/`, `plan` | pending |
| S | A person listens to the sounds of the models and of the synthesizer, and plays the ready animations in the game | `audio make`, `anim make`, `new emotes` | pending: needs ears and a game client |
| M | `map` counts the .ymap files that are loaded around one place, to name the maps that fill `MapDataLoadedNode` | `map merge` or `map info` | idea |

Done means: `python tests/run_tests.py` green on the final tree, `fivemforge doctor` without problems from the installed launcher, every template passing `check` and its specs, every guide command in the docs existing (tested), `QUALITY.md` scored from things that were run.
