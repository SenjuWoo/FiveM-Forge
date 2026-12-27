# Plan

Open work only. What is done stands in `CHANGELOG.md` and in git.

## Open work

| # | Package | Files | State |
|---|---|---|---|
| N | Test on a real server with a licence key and two game clients | `server`, `live`, `probe` | pending: needs a person with key and game |
| P | `plan` on short requests it was not tuned on: `plan_eval.json` is now 367/384 first (382/384 top-4) and `short` 251/253 first (253/253 top-4); re-measure on a fresh unseen set | `knowledge/intents/`, `plan` | pending |
| S | A person listens to the sounds of the models and of the synthesizer, and plays the ready animations in the game | `audio make`, `anim make`, `new emotes` | pending: needs ears and a game client |

Done means: `python tests/run_tests.py` green on the final tree, `fivemforge doctor` without problems from the installed launcher, every template passing `check` and its specs, every guide command in the docs existing (tested), `QUALITY.md` scored from things that were run.
