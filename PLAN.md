# Plan

Open work only. What is done stands in `CHANGELOG.md` and in git.

| # | Package | Files | State |
|---|---|---|---|
| N | Test on a real server with a licence key and two game clients | `server`, `live`, `probe` | pending: needs a person with key and game |
| P | `plan` on short requests it was not tuned on: 28 of 40 fresh ones found the right route first, 35 of 40 had it among the answers (2026-12-26; those 40 are in the tests now, so measure with new ones) | `knowledge/intents/`, `plan` | pending |
| Q | `asset check` on a prop pack whose .ytyp names about 80 missing models: one line with the count and a few names instead of 80 | `assets/`, `asset check` | pending |

Done means: `python tests/run_tests.py` green on the final tree, `fivemforge doctor` without problems from the installed launcher, every template passing `check` and its specs, every guide command in the docs existing (tested), `QUALITY.md` scored from things that were run.
