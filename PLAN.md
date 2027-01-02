# Plan

Open work only. What is done stands in `CHANGELOG.md` and in git.

## Open work

| # | Package | Files | State |
|---|---|---|---|
| N | Test on a real server with a licence key and two game clients | `server`, `live`, `probe` | pending: needs a person with key and game |
| P | `plan` on short requests it was not tuned on: `plan_eval.json` is now 367/384 first (382/384 top-4) and `short` 251/253 first (253/253 top-4); re-measure on a fresh unseen set | `knowledge/intents/`, `plan` | pending |
| F | The whole way of `preflight` with a person: one asset and one script, a real key, the real game | `preflight`, `live/forge-preflight` | pending: needs a person with key and game |
| S | A person listens to the sounds of the models and of the synthesizer, and plays the ready animations in the game | `audio make`, `anim make`, `new emotes` | pending: needs ears and a game client |
| H | `host push` with its search for the work of others on a rented host where several people upload | `server/others.py` | pending: simulated and tried with a local OpenSSH server only |
| K | Count the kinds of models that are loaded at a place (the client has room for about 65,000): read the game's own `.ymap` and `.ytyp` once, then answer for one place, for two places at once (the character room and the spawn), and for what each map resource adds. Tried by hand on build 3889: a place in the city about 36,000, two far ones about 50,000 | `map`, `atlas`, `check` | pending: the numbers are counted from files, never compared with a client |
| R | Relief for clothes made from a mesh: take folds and seams from a jacket of the game on the same skeleton (nearest point with a like normal and arm weight, its normal map turned into the own tangents). Done by hand once, about 47 s for 2048 pixels, seen in Blender only | `clothing model`, `ped from` | pending: first somebody looks at a model made that way in the game |
| G | Dark steps in the paint around the wheel arches of a car the forge generates itself (`vehicle new` without a model): the normals are tilted where the arch is cut out of the side. Brought models do not have it | `blender/vehicle_car.py` | pending |
| L | 2.5.1 out of the lessons of 2027-01-02 in `lesson-inbox/` (each has a checked part): first `members()` in `server/startup.py`, then empty `[local]` and `onesync` in `server create` and `devcopy`, one key for all test servers, the join link, `live` puts the player into a ped, `probe` names developer mode and the limits of `localGame`, a ped that does not react. Then the release by `docs/RELEASE.md` | `server`, `preflight`, `live`, `probe` | in work |

Done means: `python tests/run_tests.py` green on the final tree, `fivemforge doctor` without problems from the installed launcher, every template passing `check` and its specs, every guide command in the docs existing (tested), `QUALITY.md` scored from things that were run.
