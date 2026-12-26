# Plan

Open work only. What is done stands in `CHANGELOG.md` and in git.

| # | Package | Files | State |
|---|---|---|---|
| N | Test on a real server with a licence key and two game clients | `server`, `live`, `probe` | pending: needs a person with key and game |
| P | `plan` on short requests it was not tuned on: about six of ten of 30 new ones found the right route first (2026-12-26, then added to the tests; measure with new ones) | `knowledge/intents/`, `plan` | pending |

Done means: `python tests/run_tests.py` green on the final tree, `fivemforge doctor` without problems from the installed launcher, every template passing `check` and its specs, every guide command in the docs existing (tested), `QUALITY.md` scored from things that were run.
