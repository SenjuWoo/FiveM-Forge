# checker: check, boot, test, optimize, audit

**check says what to do first**
- `check <path>` begins with one sentence ("1 thing stops it from working, 6 can be exploited"), then the five findings to repair first, each with the code or the exact edit, how sure it is and why it matters. `--full` lists everything.
- `check <path> --next`: one finding, complete. `--apply`: makes all safe edits, checks again and takes back what breaks something; `--dry` shows them. `--undo`: the files as they were.
- What nobody can know, like how many at once or how often, comes as a choice: `check <path> --apply <id>:2`.
- About 60 new rules, among them values from clients that are no whole number, stock and money that is taken half, wrong SQL parameters, handlers for events of other resources, state bag filters. Fewer false alarms: blips and cameras after a stop, clamp helpers with `and`/`or`, `%d` in file names, free cards, pages of build tools.
- A second check of files that have not changed takes seconds; `optimize`, `audit` and `check` share it.

**Everything is really used**
- `boot <resource> --drive` and `check <resource> --run`: every event, callback, command, key, menu, dialog, target option, place and page message once like a player and up to 60 times like a cheater, then a stop and a start with players in the game. It reports script errors, money out of nothing, robbed players, loops that pile up, answers that never come, a page that keeps the mouse, objects left behind; and what was not called.

**The simulator is closer to the server**
- Net events reach only resources that registered them; `AddEventHandler` alone does not open an event to clients. Natives raise on dead entities as the server does. State bag filters are exact. Unknown commands, chat, exports with several results, and what a script sets on peds, vehicles and players (cuffs, animations, controls, doors) are remembered.
- For tests: `sim:mock` also supplies natives the simulator does not know; `p:list()` and `p:pick('Buy')` for `lib.showMenu`. `p:login` names an option it does not know. `test --filter` is green when the named tests are.
- Whoever is killed with `p:damage` knows the killer and the weapon, so `baseevents` reports them.
- `test` without specs points to `check --run`.

**optimize tells numbers, no grade**
- The resource runs far away and at up to eight of its own places. The answer has the native calls and the time each second, the three most expensive places with file and line, and a scale: good, look, bad. `grade` and `top_issues` are gone: read `says`, `each_second`, `most_expensive`, `bars`.

**audit sees more back doors**
- JavaScript and C# files, names put together from pieces, scripts written into other resources or into files that run, commands and rights for one fixed player, code that comes over the network. Compiled `.net.dll` files are named as not readable.

**plan and guides**
- New routes in English, German and Spanish: repair a script, undo a repair, try everything out, see what a script costs. New guide `checking`; `optimization`, `test-api` and `security` updated.
- `explain` knows `Execution of native ... in script host failed` and `Cannot read properties of undefined`.

**For developers of the forge**
- `tests/bench.py`: planted bugs and their correct versions; `tests/fixtures/bench/score.json` may only rise. A rule hands over `edit`, `safe` and `choose` (`lint/choices.py`). `flow.py`, `taint.py`, `lint/scripts.py`, `values.py`, `network.py` and `nui.py` are several files now, one subject each. `commands/testing.py` gave its parts to `staging.py`, `script_scope.py` and `observed.py`.
