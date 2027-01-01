# How the forge is built

For people and agents who change the forge. Using it: `AGENTS.md`.

## The idea

An agent that works on FiveM fails in three ways: it remembers an API that changed, it cannot see whether its work runs, and it fills its context with documentation. So the forge

1. answers from pinned data, with a short answer first (`plan`, `atlas`, `find`, `guide`, `native`, `api`, `data`, `search`, `explain`);
2. runs the work without a game: FiveM's own Lua VM and scheduler with simulated players, a MySQL dialect and the real ESX, QBCore, Qbox and ox sources (`test`, `boot`), static rules (`check`, `audit`), a real asset converter with read-back (`asset`), a keyless run of the real server (`server scan`);
3. starts every job from something that already passes those checks (`new`, `vehicle`, `map`, `clothing`, `weapon`, `audio`).

Everything is a command that prints one JSON document. The MCP server is five tools over the same commands.

## Layout

| Path | Holds |
|---|---|
| `fivemforge.cmd`, `fivemforge`, `src/start.py` | launchers of Windows and of Linux, macOS, Git Bash; both run the last one by its path, so the caller's folder stays out of Python's search path |
| `src/fivemforge/registry.py`, `calls.py`, `cli.py` | commands and components with an index, so that a start loads one module; how words become a call and how a wrong one is corrected; output and exit codes |
| `src/fivemforge/util.py`, `net.py`, `prepared.py` | shared helpers; downloads and archives; tables that are made once and read back until their sources change |
| `src/fivemforge/commands/*.py` | thin command functions; loaded automatically |
| `src/fivemforge/commands/setup.py`, `toolchain.py`, `installing.py`, `begin.py` | what a PC needs: packs and components, doctor; the compiler, .NET and Blender the forge brings itself; launcher, PATH and agent skill; the installer a person sees (`Install.ps1`, `START-HERE.bat`, `start-here.sh` only find Python and start it) |
| `.claude-plugin/`, `bin/` | the repository as a plugin and its own plugin shop, for Claude Code and Codex; `util.is_plugin` keeps the tools of such a copy in the folder of the user |
| `forge_mcp.py`, `src/fivemforge/waiting.py` | MCP server; the process that waits for its next call with everything loaded |
| `src/fivemforge/lint/*.py` | rules for `check`; loaded automatically. `lint/kept.py` keeps the answer of a long run until a file changes, `lint/choices.py` the repairs a person has to pick |
| `src/fivemforge/luaparse.py`, `luatokens.py`, `resources.py` | CfxLua parser with scopes; manifest reader, globs, load order |
| `src/fivemforge/survey.py`, `unknown.py`, `sqltables.py`, `constants.py`, `projectmap.py` | an existing server: its config and clashes; the core, tables, settings and buckets of a framework nobody documented; SQL by grammar; what an expression can be; the map file |
| `src/fivemforge/sim/`, `simrun.py`, `simbuild.py`, `native/` | the offline engine: Lua side, plan builder, C++ host |
| `src/fivemforge/flow*.py`, `reach.py`, `taint*.py`, `surface.py` | who can call what, also through a project's own register functions; where client values go and what is proven about them (interfaces in the headers of `flow.py` and `taint.py`; a file beside them holds one part: a script, a side; values, calls, shapes); `check` and `surface` share it |
| `src/fivemforge/staging.py`, `script_scope.py` | what a run needs around a resource (framework, libraries, server, settings); which scripts it executed |
| `src/fivemforge/versions.py`, `oldstate.py` | `compare`: the old and the new version started side by side (`sim/have.lua` says what a running one has), the old one twice, so that chance does not count; an earlier commit as files |
| `src/fivemforge/server/others.py` | what every upload checks about the work of other people; `push`, `rollback` and `mailbox` ask it |
| `src/fivemforge/server/logcompare.py` | `explain --good`: a log of a bad session beside good ones |
| `src/fivemforge/drive.py`, `observed.py` | `check --run`, `boot --drive`: every way in with good and hostile values (`sim/drive.lua`, `drive_pages.lua`), and what was seen as findings |
| `src/fivemforge/verdict.py`, `repair.py`, `lint/rank.py` | how `check` answers: the order, `--next`, `--apply`, `--undo` |
| `src/fivemforge/audit.py`, `auditlua.py`, `auditjs.py` | what `audit` searches for in foreign code: text of a website or a player that is run, files of others that are written, hidden names |
| `src/fivemforge/jshtml.py`, `jsscan.py`, `ownreads.py`, `stakes.py` | helpers of the rules: page values that become HTML, files a script reads itself, who gains from a state a client writes |
| `src/fivemforge/realrun.py`, `server/hidden.py` | server scripts in the genuine FXServer in monitor mode, no key, on a desktop of its own |
| `src/fivemforge/probe.py`, `probe_reading.py`, `golden.py`, `golden_sources.py`, `live/` | resources that measure assets in a running game, and their results in words and as a page; one sample of every kind; control of a development server |
| `src/fivemforge/preflight/`, `live/forge-preflight/` | `preflight`: `preflight/what.py` which test a change needs, `preflight/notes.py` what was proven for which bytes, `preflight/statebags.py` who writes a state bag, `preflight/room.py` the test server, `preflight/hearing.py` what the person answered and wrote, `preflight/steps.py` look, run, start, read; the resource that asks the person. `server/way.py` takes the state from there for `host plan` |
| `src/fivemforge/vehicles/looks.py`, `vehicles/measure_look.py`, `blender/vehicle_tone.py`, `blender/vehicle_show.py` | how a car looks in the game: the faults that can be counted, the table from the game's own cars (`knowledge/data/vehicle_look.json`), shade, glass and lamps while a car is built, the nine pictures |
| `src/fivemforge/proven.py` | which kinds were seen working in the game: `knowledge/data/proven.json` for everybody, a file of the same name in the forge's home for this PC; `cli.py` puts its line into every answer about an asset |
| `src/fivemforge/policy/`, `economy/`, `shop.py`, `sheet.py` | rules of the platform in the files of a server; prices, pay and a design played for months; everything a buyer needs; the pages and charts they write |
| `docs/GALLERY.md`, `docs/gallery/` | 24 things with their commands, and the sources they need |
| `src/fivemforge/server/` | builds, start and scan of a server, update, backup, migrations, txAdmin recipes, database; `server/scope.py`: the resources a server really starts, in order |
| `src/fivemforge/server/ready.py`, `server/admins.py` | `server create --ready`: the steps from an empty folder to the licence key, each by the code of its own command; who is an admin, and which group each framework asks for |
| `src/fivemforge/live/forge-live/` | the companion in the game: `placement.lua` the list and its operations, `gizmo.lua` mouse and drawing, `menu.lua` the command /forge, `shared.lua` what a row may hold; `server/placement.py` its commands, `server/writeback.py` from the list into a .lua or a map |
| `src/fivemforge/project/` | the file FORGE.md that a project carries with it: `project/paper.py` its parts and lists, `project/facts.py` what the forge writes into it and what waits for an upload; `projectmap.py` is the long map of `survey --map` |
| `src/fivemforge/crash/` | `crash/minidump.py` reads a dump, `crash/meaning.py` turns code and module into words (each row says how sure it is), `crash/logs.py` the game log and the client log of that time |
| `src/fivemforge/dev/` for `dev` | `dev/files.py` what a changed file means, `dev/cycle.py` one round (check, bring, restart, errors), `dev/watcher.py` the process in the background, `dev/session.py` start, wait, stop, `dev/doors.py` a server on this PC, `dev/host.py` one at a hoster; `server/trial.py` holds what lies there for a try and gives the old files back |
| `src/fivemforge/server/` for `host` | `server/hosted.py` the server and its address, `server/sftp.py` one signed-in session, `server/changes.py` what changed since a commit, `server/transfer.py` compare, write, read back, put aside, rehearse; `server/push.py`, `server/rollback.py`, `server/sync.py`, `server/way.py` (plan, test), `server/updates.py` (pack), `server/mailbox.py` (while the server runs) are the actions; `server/deploys.py` keeps what was done: tag `live` (or `forge/live/<name>`) is what lies there, `forge/deploy/<n>` one upload, branch `forge/server/<name>` what was found there; `server/serverfiles.py`, `server/compare.py`, `server/oldcopy.py`, `server/texts.py` are the parts of a comparison |
| `src/fivemforge/rage.py`, `dotnet/rage/` | asset converter (CodeWalker.Core, built on this PC) and texture encoder; `assets/order.py` checks and sorts the list of a `.ydd` or `.ytd` |
| `src/fivemforge/vanilla.py`, `place.py`, `place_view.py`, `clothing/body.py` | the installed game, only read: index of its archives; what stands at a place, single files into the cache; pictures of it; the freemode body |
| `src/fivemforge/pictures.py` | contact sheets, and the one place that decides whether a picture may be written over (`place`, `folder`, `sign`) |
| `src/fivemforge/graphics.py` | timecycle and visual settings |
| `src/fivemforge/optimize.py`, `cost.py` | what a resource costs: loops counted by running them (`sim/measure.lua`), slow code, textures, models |
| `src/fivemforge/audio/` | sounds: `audio/local.py` asks the models on this computer through AssetForge, `audio/synth.py` is the fallback without any, `audio/effects.py` changes, `audio/look.py` measures and draws, `audio/wave.py` and `audio/packs.py` write what the game plays; `audio/radio.py` makes stations for the radio wheel, `audio/stations.py` follows them from the list to the wave, `audio/show.py` speaks a text, `audio/icon.py` adds a picture to the wheel; `audio/places.py`, `audio/rooms.py` with `audio/occlusion.py`, and `audio/sirens.py` write zones, interiors and siren sets, `audio/rel.py` reads settings quickly, `audio/extract.py` takes sounds out of banks and out of the game; `audio/world_action.py` and `audio/radio_action.py` hold their answers |
| `src/fivemforge/anims/` | animations: `anims/compose.py` turns poses in words into bones, `anims/edit.py` changes and joins clips, `anims/timing.py` finds the moments for sounds, `anims/picture.py` draws |
| `src/fivemforge/nanguard.py` | does a guard in a dispatcher cover a value of the client |
| `src/fivemforge/blend.py`, `blender/` | headless Blender with Sollumz in its own profile |
| `src/fivemforge/packing.py`, `handover.py` | `package`: what ships and what is refused; the overview for several resources and what belongs into files of others |
| `src/fivemforge/scaffold.py`, `templates/` | `new`: one folder per template; `_parts/` holds what several templates and recipes share; `_parts/signs` is the page of the modules, `_parts/kit` that of the templates |
| `src/fivemforge/modules.py`, `merge.py`, `inside.py` | recipes that fit together: needs, order and clashes; writing them into a resource with a record; what is inside, update, removal |
| `src/fivemforge/nativewishes.py`, `knowledge/native-wishes.txt` | natives by meaning: a wish in words leads to the natives for it |
| `templates/_parts/kit`, `looks/<look>`, `games`, `phone` | the page kit: how parts are built (`kit.css`, `parts.js`, `nui.js`), the seven looks (only `look.css`, fonts, and the shapes of HUD and loading screen), the game kit, the bridge into phones. A template asks with `"look"`; a page takes no colour, font or corner from anywhere else, so `ui wear` can exchange them |
| `src/fivemforge/uishot.py`, `uiplay.py`, `uireport.py`, `uihost.py`, `uiicons.py`, `uimap.py`, `uicontrast.py`, `ui/` | `ui`: the browser, the steps of a scenario, the scripts behind the page, a run, what it finds, the phone and the picture around a page, icons, the map of the city, whether a text can be read; `ui/clock.js` gives a page its own time for `--hz` |
| `src/fivemforge/guides.py`, `knowledge/` | guides, planning intents, error table, native and data tables |
| `src/fivemforge/atlas.py`, `knowledge/atlas/` | what a word means and what an idea is made of: entries, decision trees, pictures drawn in text |
| `src/fivemforge/finder.py`, `knowledge/words.json` | `find`: from everyday words in three languages to names of the game, over all tables |
| `.forge/` (ignored by git) | built tools, downloads, framework sources, test servers, caches |
| `research/` (ignored by git) | the sourced dossiers the knowledge was made from |

## Adding things

Files are found, never listed: a new module, guide, intent file, error file, template or rule file works without touching another file. Two builders therefore never edit the same file.

| To add | Write | Contract |
|---|---|---|
| a command | `commands/<area>.py` with `@command(...)` | header of `registry.py`; one that shortens its answer offers `--full` or `--limit` (tested) |
| an optional tool | `component(id, unlocks, probe, size, needs)(install)` | pinned version and SHA-256, installed below `.forge/`, probe fast and offline, a row in `upstreams.json` |
| a rule | `lint/<area>.py` | header of `lint/__init__.py`; silent on the framework sources; bad and good cases in `tests/fixtures/lint/` or beside its own test; every finding names a fix |
| a template | `templates/<kind>/template.json` + `files/` | header of `scaffold.py`; every combination passes `check` and its own specs |
| a recipe | `knowledge/recipes/<id>/recipe.json` + `files/` | header of `commands/recipes.py`; it comes with a spec that passes in an empty resource and inside a server with a character screen (`p:login()` before the player is moved) |
| a module: a recipe that others can stand beside | the same folder with `modules/<id>/`, `needs`, `provides`, `globals` | header of `modules.py`; `tests/test_modules.py` puts it together with others at random |
| a finding about server.cfg | `RULES` in `server/cfg.py`, found by its `check` | `check <server>` shows it; `server/startup.py` has the order things start in, `server/libraries.py` the copies of libraries |
| a framework | adapters in `templates/_parts/framework/`, helpers in `sim/shims/frameworks*.lua`, `CORES` in `frameworks.py`, calls in `knowledge/frameworks/*.json` | `new <template> --set framework=<name>`, `p:login()`, `api` and `port` take them from there |
| a guide | `knowledge/guides/<topic>.md` | front matter in `guides.py`; under 9 KB or split into sections that stand alone |
| a word or an idea | an entry in `knowledge/atlas/<group>.json` | `words` are what beginners type, no word twice; every line in `run` is tried by a test, and one of a command that is not there is left out of the answer |
| a word for `find` | `knowledge/words.json` | `same`: everyday word to the words the names of the game use; `kinds`: which list a word means; `picks`: the right answer by hand, after looking at its picture |
| a row the source of a table lacks | `knowledge/data/additions.json` | laid over the downloaded table; each block names where its rows were read |
| a route for `plan` | `knowledge/intents/<area>.json`, a line in `knowledge/route/cards/<area>.json`, a place in `knowledge/route/areas.json` | phrases people type, then commands in order; `"lookup": true` marks a route that only answers a question. A step that is another way to the same thing says `instead` in its `why`: `next` leaves it out once the first way was taken. "The router" below |
| a wish no tool can do | `knowledge/route/gaps.json` | what people type, the truth in `say`, the `nearest` routes, what a person can do `by_hand` |
| a word for `plan` and `search` | `knowledge/route/english.json`, `knowledge/route/german.json`, `knowledge/route/spanish.json`, `knowledge/route/names.json` | a word stands in one row only |
| an error | `knowledge/errors/<area>.json` | regex on the text the platform prints, meaning, fix; `knowledge/errors/general.json` answers for a whole family when no exact row fits, the first one wins; `reload` names a row of `knowledge/data/reload.json` when the fix changes files |
| a data table | `knowledge/data/<table>.json` + the entry `data` needs | source, version and licence in the file |
| a ready sound | `knowledge/data/sound_recipes.json` (layers for the synthesizer) and `knowledge/data/sound_prompts.json` (words for the model) | the same name in both; null as words for pure tones; tested: it renders, a loop closes |
| a ready animation | `knowledge/data/ped_motions.json` | header of `anims/compose.py`; tested: no joint too far, no limb short of its target, every sound exists |
| a size limit | `knowledge/data/budgets.json`, read through `budgets.judge` | [median of the game, note above, warn above] per kind and measure |
| what a change needs | `knowledge/data/reload.json`, read through `reload.note` | a command that writes game files answers with `after_a_change`; guide `reload` shows the same table |
| a Blender job | `blender/<job>.py` run by `blend.run` | input from `args`, output through `done`; verify files, the exporter says FINISHED on failure |
| a test | `tests/test_<area>.py` | helpers in `tests/support.py`; `@needs(...)` for optional components |

## Rules for commands

- One JSON document on stdout; nothing else. Exit 0 ok, 1 findings, 2 named failure, 3 forge bug.
- Failure is `ForgeError(message, fix, next=command)`: what is wrong with *this* input, how to fix it, the exact next command.
- A default answer stays below 8 KB: counts, the first rows and how to see the rest (`util.clip`). `--full` or `--limit` gives more.
- The result says what was proven and what was not (`"checked"`, `"not_checked"`), and usually has a `next`.
- No prompt, no window, no network unless the command is about the network. Paths in and out are the caller's.
- Outputs are written only where the caller said; an existing file that the forge did not make is not overwritten without `--force`.
- Help is short: one line per command and argument, two or three examples.
- An option belongs to actions. Its help says so by beginning with them, `"build, mlo: keep the XML there"`, or `arg(..., on="build mlo")` does; an option
  without either belongs to all. The page of an action, and what the action accepts, come from there; `tests/test_calls.py` compares it with what the code
  of the action reads.

## Start-up

`plan` and `guide` answer in about a tenth of a second, and an agent calls them all day. So: a module of `commands/` imports what its other commands need
inside the functions that need it; no `dataclasses`, `typing`, `subprocess`, `hashlib`, `urllib`, `zipfile` at the top of what every start loads (`util`,
`registry`, `calls`, `cli`, `prepared`, `guides`, `planning`); a table that takes more than a few milliseconds to make goes through `prepared()`.
`tests/test_calls.py` fails when a start loads more.

## The router

`plan` reads a request in five steps, each a file in `route/`:

1. `route/words.py`: the language, and the request in English words. German compounds come apart. `route/names.py`: cars, weapons and peds become their kind, and their names fill `<model>` in the commands.
2. `route/reading.py`: one word stands for all with the same meaning (`cop`, `sheriff` -> `police`); what is not wanted (`without esx`), the framework, whether something is broken or asked for; typing errors.
3. `route/ranking.py`: every route gets a score from its best phrase, from how much of the request it knows, and from what it is mostly about. Rare words weigh more. What follows `with`, `that` or `when` only describes and weighs less.
4. `route/decide.py`: `do` when the score, the lead over the second and the known part say that it is right (`SURE`), else `choose`; `ask` when no thing was named; `gap` for a wish without a tool. A request that is a phrase of a route word for word goes there.
5. `route/answer.py`: the steps with names and framework filled in, or the lines to choose from.

A card says two things about a route: `if`, the line a person reads when he has to choose ("Players shall park their own cars and take them out again"), and `also`, more ways to ask. `not` holds words that lead elsewhere. A route without a card or an area works, with its title as the line; `tests/test_route.py` asks for both.

The requests in `tests/fixtures/plan_unseen.json` were written before anybody tuned a word and are never read, only counted. Tune on `tests/fixtures/plan_spoken.json` (`python -X utf8 tests/test_route.py --misses`), then look at the totals of both. The aim is right at first in 80 of 100, among the first three in 95, sure and wrong in fewer than 5; of the unseen ones 2.0 reaches 75, 91 and 3.

The way to finished work: `work/job.py` the job file of a folder with wishes, steps and checks, `work/made.py` the memory of a template, `work/after.py` the one place behind every command (`cli.answer`) that ticks steps and adds `still_the_template`. A command needs to do nothing for it; `check`, `test`, `boot` and `package` are judged by their `path`.

## Rules for knowledge

- Only what was verified: read in source at a commit, run, or stated in current official documentation. Anything else is marked "reported".
- Written for an agent in the middle of a job: what to do, the exact call, the trap. No history, no marketing, no repetition of what a command can answer.
- Every claim about an API names the version it was checked against. Legacy and Enhanced differences are stated where they matter.
- A new look is a folder in `_parts/looks` with `look.css`, `hud.css`, `loading.css`, `fonts.css` and `fonts/`; `tests/test_looks.py` measures its contrast. A look differs in structure, not only in colour.
- Code in guides runs: it is either in a template with specs or tested by a snippet test.
- Facts from licensed or unlicensed third parties are restated, not copied; bundled data keeps its source and licence in the file and in `THIRD-PARTY.md`.
- `runs: yes` in the head of a guide boots its Lua blocks as one resource, `runs: qbox` with that framework before it; other languages are read by their own reader (`tests/test_guide_code.py`).
- Command lines in guides, atlas and routes can be typed as they stand (`tests/lines.py`, `tests/test_guide_lines.py`).
- A guide starts with what to do and has at most 9,000 characters.
- A number of guides, commands or natives in a text is counted by `tests/test_counts.py`: exact, or as `100+`.

## Two editions

FiveM for GTA V Legacy and FiveM for GTA V Enhanced are separate platforms: different server binary, Lua 5.4 against 5.5, Node 22 against 26, Mono against .NET 10, `stream/` against `stream_enhanced/`, other natives and stricter defaults. Commands that depend on it take `--edition legacy|enhanced|both` (default legacy). Code the forge writes uses the common subset.

## Tests

`python tests/run_tests.py` runs every module in parallel; `-k` and module names narrow it. Tests that need an optional component skip themselves when it is absent, so CI without Blender or .NET stays green and a full checkout tests everything. A bug fix starts with the failing test. `--slow N` names the slowest tests, `--needs rage,ffmpeg` runs the modules that need these components.

`python tests/quality.py` holds the limits of the code itself: at most 15 branches in a function, 500 lines in a file, the rules of ruff named in `pyproject.toml`, nobody imports a module of `commands/`, and with `--types` pyright. `tests/quality.json` lists what was above them; it only gets shorter (`--update`).
