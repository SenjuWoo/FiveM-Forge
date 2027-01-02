# Changelog

## 2.6.0 - 2027-01-02

The person gives the idea, the AI does all of it, the way this server does it.

- **New `missing <name> <server>`**: was a new car, item, weapon, job, gang or emote forgotten somewhere? It compares it with the others of its kind on this server and names the lists and picture folders where most of them stand and the new one does not, with a line that shows how another one is written there. It knows no server by heart, so it also fits a framework of your own; `--like a,b,c` names the others where they stand in the database only. `add`, the routes for cars, items, weapons and jobs, and wishes such as "my new car is not in the admin menu" lead there.
- `plan` no longer proposes a new staff panel or phone app when a wish says "in the admin menu" or "in the garage app": these are places the server has.
- `plan` puts the server you work in into its commands, not the one that was started last, which is often the test server.
- The instructions for AI agents say what was assumed too often: work out what is meant, look how this server does it before building, forget no place, and make it quick to try in the game.

What the first tests with a person in the game brought up:

- `preflight start` ended with an internal error in a project whose folder is the `resources` folder itself and whose server.cfg starts a whole `[folder]`.
- **The licence key is asked for once.** The first test server says why Cfx.re wants one and names the page and the file to open for the person (`open_for_them`); every later test server on this PC takes the key from there. The key never stands in an answer.
- **New `preflight done`**: what the person has accepted leaves the test server again, with its line in server.cfg and its cache. What another resource there needs stays (frameworks, libraries), and so does what changes the picture; what nobody accepted stays and is named. `host test ok` leads there. What goes live always comes out of the project, never out of the test server.
- A car, a map, clothes or a ped are tested in the light of the live server: `preflight start` brings the resources along that change colours, light or weather (timecycle files, `visualsettings.dat`).
- After the start the answer holds a link that joins the test server, so nobody has to type into F8 (Legacy).
- **`live quit` and `preflight stop --game`** close the game on the test server without its question "Are you sure you want to quit?". When it hangs it is ended from outside, the game and its own starter and nothing else. A game that is not on that server is left alone unless you say `live quit --force`.
- **`live ped <model> --wear`** puts the player into a ped, `--clear` gives the old model back. `preflight start` names it for add-on peds.
- `probe`: a ped it shows no longer fights who walks into it, and the end no longer drops the player through the map.
- `probe make` names the test server first. It says that `localGame` needs developer mode (`+set moo 31337`) and cannot find the files of `data_file`, so add-on peds and cars stay unknown there.
- A `ui` or a test run that is stopped from outside takes its hidden browser along. It stayed in the background and slowed the PC down (Windows).
- Two copies of the forge that share one tool folder no longer rewrite each other's table of natives, which made a test fail now and then.
- New guide `light-and-sky`, measured in the game: more depth by day, soft sun shadows that keep people and lamp posts, clouds on a sunny day, the tint of the shade, why one PC has no sun shadows, and a whole sky pack from a script instead of replaced weather files.
- A look made by a script did nothing, or kept its old values, after its resource restarted: the example in the guide and the photo module empty it first.
- `check` called `sv_enforceGameBuild 3717` a build nobody can run. It is the old number of 3751, and FiveM still takes it: a hint now, not an error.
- **A test server runs the same game as the live one**, so FiveM no longer restarts when somebody goes from one to the other. `server create` and every `server start` take the game build, `sv_pureLevel` and the pool sizes from the server.cfg of the project, or of `--live <folder>`; what was set differently on purpose stays and is named. The copies of `preflight` and `server devcopy` lost the pool sizes.
- A new server starts without a complaint: an empty `[local]` folder is no error, and `set onesync on`, which current server programs refuse with a warning, is no longer written. OneSync is on by default.

## 2.5.0 - 2027-01-01

Before players see it: which test a change needs, a small server on your PC for it, and cars that look like those of the game.

- **New command `preflight`**: between "changed" and "uploaded". It names for each changed resource which test it needs (none, without the game, a real server, a person, two players) and the file and line that ask for it. `preflight run` does everything that needs no game. `preflight start` makes a small server beside the project, with the changed resources and only what they need, or renews the last one, and says how to join. `preflight read` takes answers, script errors and crashes out of the logs. The result is kept for exactly these files: one changed byte makes it old, a changed README does not. It informs and never holds an upload back.
- Short questions stand in the game and are answered with Y or N. They come from `--ask` or from `tests/preflight.json` of the resource, which can also name the place and the items the test needs.
- **You say in the game what you want changed.** After an N there is a line for what is wrong, and `/preflight the sign is too low` sends a remark from where you stand. `preflight read --wait 600` waits for it and hands words and place to whoever works on it; `preflight start` loads the next try into the running server. The whole round works over MCP.
- The test server is kept apart from the live one: this PC only, at most 10 slots, not in the list, a database on this PC, and no setting of the live server that is a key, a login or a webhook. When one of its settings says otherwise it is not started, and the answer names the setting without its value.
- `host plan` says what was never proven and puts that test in front of the upload. For a changed README it no longer asks for a try in the game. New guide `preflight`; "test before live" and the like lead there, in three languages.
- **Cars made from a model look like cars of the game.** Measured on 75 of them: windows had black bars and smudges, clear covers turned lamps into white plates, black lamp frames glowed, a light strip on the boot burned day and night, seats and plastic were far too dark, large panels had blotches, tyres without a picture were flat black, door frames repeated their latches twelve times a metre. Make such a car again from its model: `vehicle new`.
- **`vehicle view <resource, .yft or game car> --out look.png`**: nine pictures of the finished files with the shared pictures, the shade, the dirt and the lamp numbers of the game, by day and with the lamps on, and what gives a converted car away. Hold a car of the game beside it: `vehicle view sultan`. Any paint with `--paint 1f6f4a`.
- Lamps, chrome and large panels, held against the same 75 cars: the game draws the glow of a lamp at its bone, and that now stands in the lens instead of the middle of the whole unit; exhaust tips and other smooth metal are dark mirrors instead of white plastic; plain panels have no dark triangles; the rear window has its wires without the small box below them. `vehicle view` shows where the glow stands and names a lamp whose bone is too far from it.
- `vehicle new --parts "...=headlight_l"`: named lamps, doors and windows tell which end is the front. Only the plain words did that before, and a car could come out the wrong way round.
- `vehicle new` says in `model.thinned` what the limit of triangles cost: how much of the outside and the inside is left, which objects lost the most, and the `--triangles` that loses nothing. A little over the limit flattened the dashboard, and the answer named only the totals.
- Guide `voice`: with pma-voice `setr voice_useSendingRangeOnly true` belongs into the configuration. Without it a shout is heard no farther than the listener's own range. The guide and the explanation of the log line said the opposite.
- Guide `peds`: another face or colour for a finished ped. Guide `vehicle-model`: glass, lamps and shade in numbers, and why another paint shader needs other maps.
- A missing export is not caught by `pcall(exports.shop.GetPrice)`: the guide and `explain` show the form that works.
- Tyres of such a car turned pale and smeared as soon as it was a little dirty: the dirt was laid out like that of the body. It follows the tyre now, as on all 57 tyres measured, rims get an even layer, and the side wall fills its whole ring. `vehicle view` draws the dirt on wheels and names a car that has the fault.
- The same model gives the same car: the order of the materials was left to chance, and lamps with one pane over the other could look different after every `vehicle new`.
- `host mailbox`: a session that ended right behind its last answer left the caller with "no confirmed result", although the job was done.
- Linux and macOS: ending a program that shares its group with the forge no longer ends the forge and whoever called it.
- **macOS**: starting and stopping servers and the watcher of `dev` never worked there, because the start time of a program was read from a folder macOS does not have.

## 2.4.0 - 2027-01-01

A ped without a head, although every viewer shows one.

- **Lists of models that are not sorted.** The game looks a model up in a `.ydd` by halving the list of its hashes. In a list that is not in order it misses some: that part of the ped is not there. `check`, `asset check` and `ped check` name such a `.ydd` or `.ytd` and how many entries are never found; `asset repack <file> --force` sorts the list and leaves every vertex as it is.
- **The forge wrote such files itself**: `asset bin`, `asset convert` and everything that puts several models into one `.ydd` (`ped compose --bake`) kept the order of the XML, as CodeWalker does. They are sorted now. `asset convert`, `texture set` and `asset optimize` put such a file right while they change it. Check peds you made with an older version. The converter is built again once: `fivemforge setup rage`.
- **Peds that end in an exception on the clients around them.** In the game the skeleton of a ped stands twice: in its `.yft` and in its head. All 466 heads that were read have it. `ped from`, `ped compose --bake` and `ped head` wrote none, and `ped from` made a ped without a head. They do it like the game now, and `ped check` names such a ped (`PED-HEAD`). Make your own peds again, or repair them by hand: `fivemforge guide peds#something-is-wrong`. Read from the files and from the logs of a server; not yet seen repaired in the game.
- **Strands of hair in the head** (new finding `CLOTH-HAIR`, in `ped check` and `clothing check`): brows and beards with `ped_hair_spiked` are solid blocks there. None of the game's own heads has that shader.
- **Clothes and peds from a mesh looked dead.** The neutral shine map was stored as plain black, so an item without a map of its own did not shine at all, and one with a map shone at an eighth, and not at all from a few metres away: the smaller levels of the map were black. Near models have the numbers of the game's own clothes now, a plain item the shine and the grain of a shirt, and a roughness map is laid through the values of the game's maps. A `--specular` map you made for an older version shines stronger now.
- **A test that fails since 1 January 2027**: the recipe `cooldown`, also in the templates `heist` and `quests`, compared the clock of the simulated server with the clock of the PC. The recipe is right, only its test is not. In a resource you made before: in `tests/cooldown_spec.lua` write `sim:eval('<resource>', 'return os.time()') - 5` for `os.time() - 5`.
- **A brought car with odd names**: a bone called `%^@<#&` ended `vehicle new` with an internal error. Such a file opens now, and the name stays as it is.
- **A ball in the car**: from a `.glb` with bones, Blender adds a grey ball to show them, and `vehicle new`, `clothing model`, `ped from`, `weapon` and the room makers took it for a part of the model.
- A car that came out of the game once stopped with "files read back differently": its pictures have the names of those all cars share.
- **`vehicle new --triangles`** takes from seats, linings and the underbody first and leaves the paint as it is as long as it can. Everything was thinned alike before, and doors got dents.
- `server start` on a busy PC said that the server had ended although it was still on its way.
- `ui` measures the contrast of a text a second time before it says that nobody can read it. A picture that was still loading could look like a fault on a slow PC.
- `plan` knows the wish "a part of my ped is missing" (`ped-trouble`).

## 2.3.1 - 2026-12-31

Joining a server, three things players blamed on their PC.

- **`Archetype registration failed` while somebody joins**: `explain` and the guide `debugging` say now what fills the list then. Two far parts of the map are loaded at once: the room of a character screen, the place somebody goes to, a map script that builds its floors at its start. The guide shows how such a script waits, also one whose code is locked.
- **Waiting for a load scene**: with a full list it never says that it is loaded. The spawn code in the guide `characters` gives the fine detail four seconds and waits only for the ground and the building.
- **Pages that use files of another resource** (guide `reload`): a resource that was restarted reaches everybody who joins last. A page has to stop and load once more when the files are there; one that reloads every second seems to open twice.

## 2.3.0 - 2026-12-30

Several people, one server: until now the forge looked for the work of others when something was uploaded. Now it sends there before the work begins.

- **`server_first`**: in a project with a server, every command says what is due there before work begins: nobody has run `host sync --all` yet, the last such look is older than 4 hours, or it found changes that are not taken in. `plan`, `next`, `survey` and `project` name that command as `next`, and a job started with `plan --start` begins with it. Files with a conflict that nobody has decided are named without a command. Nothing is sent by itself and nothing is held back.
- **`new_on_server`**: files of any kind that lie only on the server are named by the look and for 4 hours by the commands that begin work. No command tells you to copy them. What stands under `server_owned` is neither named nor copied.
- `host sync --apply` never puts marks around a file you have resolved but not committed. A later change on the server is merged with your decision.
- Several servers without a default one: each needs a look of its own. After a fresh clone with only the shared address, `host connect` comes first. `host connect` sends to `host sync --all`, no longer straight to the upload.
- `FORGE.md`, `AGENTS.md`, the skill, the MCP server and the guide `team` say to look first; the route for an upload connects and looks before it checks.
- The MCP tool `plan` takes `cwd`, the folder of the project. `host sync` never ticks a step of a job past work that is still open, and it closes the step that only saves the address.

## 2.2.0 - 2026-12-30

Two questions cost more time than any other: "what did the new version lose?" and "it worked yesterday, what changed?". Both have one command now.

- **`compare <resource> --old <commit or folder>`** starts the old and the new version in the simulator with a player and lists what the new one no longer has: commands, keys, exports, events, callbacks of scripts and pages, tables, columns, blips, settings, names under which something is saved on the player's PC. `first` is what is gone and still called: broken now. New errors and changed settings stand beside it. Random plates, ids and measurements do not count, because the old version runs twice. A loss that is meant gets its reason in `.fivemforge.json`. When a library is missing and a script breaks off at its start, the answer says that it saw only a part, and which command brings the library. Seconds for a script, about a minute for one that needs a whole framework.
- **`explain <bad log> --good <good log>`** puts two logs of the server or of a player's FiveM side by side: known problems only in the bad one, lines and packs that are missing now, numbers that differ, and the warnings that stand in both and are not the cause.
- **Several people, one server: every upload looks for the work of others by itself.** Until now `host push` stopped when somebody had changed the same files. Now it also stops for changes beside them (the same resources, those they need and those that need them), reads the files once more right before writing, and says in `others` what it looked at. `--force` counts only for changes that an earlier answer has shown. The same for uploads while the server runs. A rollback is not held up by neighbours.
- `explain` said that the graphics card had stopped when a log only named the graphics mod of a player (`Loaded graphics mod: ...`). It is normal now, and what is normal stands last.
- `Archetype registration failed` (the city stays blurry) names the setting, where it is stored, that it counts only after a complete restart of FiveM, and what proves the repair.
- `plan` knows four more wishes: the city is blurry; it worked before; rewrite or clean up and lose nothing; give friends a copy of the whole server.
- Guides: "It worked before" and "Blurry or missing buildings" in `debugging`; a renamed command takes the key from everybody who chose one; a page that stays locked after an error; `hidden` on an `<svg>`.
- A resource in a `[category]` that is not below a folder named `resources` finds its neighbours without `--lib`.

## 2.1.0 - 2026-12-30

- **`check` knows the callbacks of a core of your own.** `"questions": {"Core.Ask": "Core.Answer"}` in `.fivemforge.json`: every question nobody on the other side answers is an `EVENT-UNHANDLED` with the nearest name. Until now only ox_lib callbacks were followed.
- `ui` hands out the files of every resource beside the tested one and in `--lib`, as the game does. A shared page kit needs no line in the manifest for its pictures any more.
- `ui <loading screen> <scenario file>` works when the file does not say `"page": "loadscreen"`; it ended with an internal error.
- **`crash` opens the `CfxCrashDump_*.zip` a player sends**: dump, log and the name of the crash in one answer. And it finds what the log said again: the client writes its clock in UTC, which was read as the time of the PC.
- **`ped view <models> --icons --out <folder>`** draws a cut-out picture of every ped for a menu: from the front, arms down, soft light, clear ground, about 18 KB each. Animals from the side.
- New rule `PED-BARE`: `SetPlayerModel` after which nobody, or only the two people of GTA Online, gets clothes. Many models stay invisible then.
- `ui` with live scripts: an answer that arrives during a `lua` or `command` step reaches the page, and callbacks of another running resource are answered by its own scripts (an app inside a phone).
- `explain` knows `ERR_STR_INFO_2` and `Archetype registration failed`: the city stays blurry for single players.
- The kept results of `check` never lose the newest one when several are written in the same moment.
- Guides: rewriting an existing server without changing what its players see; tests that go the way of the player instead of asking the server; the mouse after a loading screen.

## 2.0.0 - 2026-12-30

The forge was gone through completely and built up again where it was needed. One way leads from a wish to finished work, small models can follow every answer, and it makes things it could not make before: doors into the buildings of the game, furnished interiors from one line, tuning parts, radio stations, phone games, whole scripts out of parts. What was made with 0.x keeps working; lines that changed are named under their part.

Before the release four small models worked with it on real jobs, and it was held against a large server that runs. What came out of both is in it:

- **As strict as the real server.** `check`, `boot` and `test` read a manifest exactly like FXServer: `apps/*/server.lua` finds nothing there, without a word (`MANIFEST-STAR`, with its repair). A client file borrowed from another resource has to be handed out by it. The simulated database refuses a reserved word behind `AS`.
- **`NUI-ORDER`**: a page that takes a script or a style from another resource stays without it when that one starts later, or was restarted before somebody joins; a loading screen can only use its own files.
- **`PCALL-EARLY`**: `pcall(exports.shop.Open, ...)` looks the export up before the `pcall` begins and protects nothing.
- On a PC with nothing on it: `server create --ready` asks for every tool the first job and the first map need before it begins, and `setup gamedata` is not stopped by one small site that turns some networks away.
- Pages for players who turned the animations of Windows off: a page that fits its letters to a box measures the right size (`transition: none` instead of one of 1 ms). `ui` tells the browser what it tests, so every PC gives the same answer; `--reduced-motion` is the other case.
- `find` goes on when one of its lists is not on the PC and cannot be fetched, and names it.
- `entityRemoved` in the simulator comes as on FXServer: the entity can still be read in the handler, only `DoesEntityExist` already says no.
- `find` shows one answer per kind of thing and how many variants it has, not five times the same bench. Files with a password are readable by their owner only.
- `asset optimize` takes the smaller picture that is in the file already, bit for bit, and only draws one when there is none; white and grey keep their colour then.
- The chat of `new phone-app --set content=chat` knows its own messages in whatever order the answer and the message come, and loses none that arrives while a room opens.
- The first words people type lead on: `code check`, the name of a way of `plan` typed as a command, `--help` behind a kind of `new` or a module of `add`, `guide phone`.

### Install, commands, agents, safety

**Install**
- One double-click on an empty PC: `START-HERE.bat` asks what you want to make, says how big it is and brings Python, the C++ compiler, .NET and Blender itself. `sh start-here.sh` on Linux and macOS. Nothing goes into the system.
- `setup` has three packs: `scripts` (the default), `assets`, `everything`. `setup --list` says how many megabytes are missing. Setup no longer needs a compiler on the PC.
- `doctor --fix` repairs: missing and broken tools, a forge that was moved, old agent skills.
- Claude Code and Codex take the repository as a plugin: `claude plugin marketplace add SenjuWoo/FiveM-Forge`, `claude plugin install fivem-forge@senjuwoo`.
- New: `install`, `uninstall`, `clean` (says what takes how much; deletes only with `--yes`).
- Guide `forge`; `plan` knows installing, repairing, updating, freeing space and connecting an assistant, also in German and Spanish.

**Commands**
- `plan` answers in about 0.15 s and `guide` in about 0.1 s (before: 1.0 and 0.6): only the module of the command is loaded.
- `fivemforge capabilities <command> <action>` shows only what belongs to this action. An option of another action is refused instead of ignored.
- A mistyped command, action or option is answered with the right line, filled in and ready to copy.
- Options between names work on Python 3.13 and newer. Oldest version: Python 3.12.

**MCP server 2.0.0**
- A warm process waits for each call: small calls answer in 0.04 to 0.2 s. Four run side by side.
- An answer comes once, as text. `isError` stands only for real failures, not for findings.
- A cancelled call stops with everything it started. Long calls report progress. Protocol 2026-07-28 and older.

**Safety**
- Unpacking an archive can no longer write outside its folder on Windows; names with drives, streams and devices are refused, size and number of files have limits.
- Every download has a checksum or a pinned commit, and goes on where it broke off.
- `server sync --all` looks without moving its bookmark: before, a dry run lost the owner's change.
- `SECURITY.md` says what the forge does on a PC and how to report a hole.

**For contributors**
- `CONTRIBUTING.md`, a template for pull requests, `tests/quality.py`: ruff, pyright, at most 15 branches in a function and 500 lines in a file. What is above stands in a list that only gets shorter.
- CI also runs the asset tests, the installer on an empty PC, Python 3.12 to 3.15 and macOS. Actions are pinned to commits; a release needs a green run of its commit.
- `run_tests.py --slow N`, `--needs rage`; long modules first; tests of pages share one browser.

**Other than before**
- `setup` without a name brings the frameworks, the browser and the tables of the game too.
- Commands that ignored a foreign option now stop with exit 2 and the right line.

### plan, next, explain: from a wish to finished work

**plan understands how people ask.** In English, German and Spanish, with slang, typing errors, and names of cars, weapons and peds.
It answers in one of four ways, named in `kind`:

- `do`: the steps, with your framework and names filled in, and `fill_in` for what only you know.
- `choose`: three to five ways, each in one plain sentence with its command. It never pretends to be sure.
- `ask`: no thing was named; the question to answer and where to look.
- `gap`: no tool makes this (a script for another game, a cheat, a finished casino). It says so, and what comes nearest.

`fivemforge plan --menu` shows everything that can be made, by area; `plan --menu vehicles` one area; `plan --route add-job qbox` the steps of one route.

**next: from the wish to finished work.** `fivemforge plan "a taxi job for esx" --start .` keeps the steps in the folder. `fivemforge next` says
what is made, what was checked and whether the files changed since, and the one command to run now. Commands tick their steps by themselves.
Several jobs, notes, another model, another day: everything stands in `.fivemforge-jobs.json`.

**Is anything of mine in it?** What `new` makes passes its checks at once. `check`, `package` and `next` now say `still_the_template` until something
of yours is in it, and `make_it_yours` names file and line of the places, prices, items and texts to begin with.

**explain answers for every family of errors**: Lua, pages, database, txAdmin, ports and files, streaming, crash windows. The exact row comes first;
without one the general answer names what this line is about. Text typed from memory (`doesnt exist`) is understood.

**search** finds recipes and single command actions too, uses the words of `plan`, and takes German and Spanish.
**guide `<word>`** opens the section that is about the word, or lists the sections; it never opens a page about something else.

New guide: `jobs` (how to ask, the four answers, working on with `next`).

For who reads the JSON: `plan` has `kind`; when it is not sure, `choose` holds the ways, `route` the likeliest one, and there are no `steps`;
`also_needs[].next` and the hits of `search` open a route with `plan --route <id>`.

### Knowledge: atlas, find, guides, tables

**Ask in your own words**
- `fivemforge atlas "<word or idea>"`: what a word means and how a thing is made for FiveM, in the words of beginners. 155 entries, from "resource" and "ytyp" to "bakery", "casino", "zombies" and "flappy bird on the phone": what it is, what the forge does for you, what is hard, what costs money or needs a permission, an example, the commands in order, the mistakes. An idea is taken apart: "a bar where I can play guitar" answers with its parts. German and Spanish work.
- `atlas tree <question>`: eleven decisions, for example which kind of interior, which way for a sound, what is broken. `atlas picture <name>`: six drawings in text, such as how a resource, server and client hang together.
- `fivemforge find "<what it is>"`: props, people, vehicles, weapons, animations, sounds, effects, icons, colours, bones, keys, places, zones, flags and more by what you call them: "a big red neon sign", "sound of a cash register", "mann der an der wand lehnt". With the size of a prop, the line of code and the command that makes its picture. `--size 1-2.5` and `--kind` narrow it.
- `guide <word>` says when it guesses (`meant`), and leads to the atlas for a word that has no guide. `catalog items bread` works in the folder you stand in. `context` says what to try when a name is found nowhere.

**New guides**
- To begin: `start-here`, `cannot-connect` (everybody, only friends, one person), `hosting`, `git-basics`, `rules-and-listing` (what the platform licence of September 2026 allows, the entry in the server list).
- To run a city: `economy` (what an hour of work is worth, signs of inflation, the queries that show them), `moderation`.
- To build: `interior-kinds` (which of six ways, and why players are invisible inside), `replace-building`, `map-animation`, `map-fields` (far models, extents, rooms, lamps seen from far, grass through the floor), `island` (Cayo Perico, roads without traffic, own land), `animation-make`, `sound-design`.
- New sections: screens in the world (writing on a television), natives that surprise, props that break or swing, hard numbers of traffic and network.
- `lookups` and `context` are written new and start with what to type.

**New tables and more in the old ones**
- Weathers, face features, limits of the game, file types, relationship groups, firing patterns, combat attributes, audio flags, light flashiness, extensions of a model, scenario flags, bound types. Camera shakes: 92 instead of 23. Pools with their size and what they hold. What effects, scenarios, timecycles, shakes and ped flags are used for.

**Corrected**
- Which way a model faces: +Y is its front, +X its right side. `asset info` said it the wrong way round.
- The ray cast example took a miss for a hit; state bag handlers get a player index on the client and a server id on the server; escrow exists on Enhanced since December 2026; one place says how heavy a car may be.
- `explain` knows `Connection timed out`, `Failed to getinfo server` and `Couldn't load resource`.

**For developers of the forge**
- Every command line in guides, atlas and routes is checked against the real options (`tests/lines.py`), every code block runs or is read by its language, guides of a framework run with it (`runs: qbox`). Guides have at most 9,000 characters; the longer ones are named in `tests/test_guide_lines.py`.
- Numbers in the readme and the documents are counted by `tests/test_counts.py`.

### Scripts out of parts

**For a user**

- **A script out of parts**: `fivemforge new script harbour --with fishing,skills,dealer` makes one resource out of finished features that fit together: what fishing reports, skills count, and the dealer buys the fish. `fivemforge add daily harbour` puts one more in. What a part needs comes along, two that do the same are refused before a file is written, and the tests of all parts run together.
- **Three ready choices**: `fivemforge new heist <name>`, `new quests <name>`, `new gathering <name>`.
- **New modules**, each with a config in plain words, texts in English, German and Spanish, tests, and a page where it needs one: fishing, hunting, mining, forestry, farming, gathering of anything, crafting, skills, daily and weekly tasks, people with dialogues, missions with steps (go, drive, work, talk, fight, hold, escort, drive somebody, waves with a boss), crews, deliveries, a taxi with customers, robberies with loot spots, races with stakes and best times, homes, pets, a camera drone, a photo mode, arcade games with lists of the best, weather events, a panel for staff, a book of the economy with taxes, a scoreboard, numbers for a web page, speed cameras, a dealer whose prices move.
- **An app in the phone**: `fivemforge add phone-app <resource>` puts one page of yours into lb-phone, Quasar, yseries, gksphone or 17mov; without a phone it opens in a frame of its own.
- **Eight minigames** on one page: lockpick, wires, code, memory, timing, rhythm, safe, slide. The server starts them, checks the time and decides.
- **For your own code**: `Activity`, `Reward`, `Can`, `Cooldown`, `Work`, `Menu`, `Objective`, `Peds`, each one line to call (`fivemforge guide modules`).
- **Items**: `fivemforge add items <resource> --server <server>` puts every item of the parts into the inventory of the server and leaves those that are there.
- **What is inside**: `fivemforge recipe --in <resource>` lists the parts, what you changed and what is newer; `--upgrade` takes the new version and keeps your files; `--remove` takes a part out.
- **Parts load in the right order**, also when they come one by one: `add` puts a part below what it uses and above what uses it.
- **The framework is remembered**: a script made for Qbox gets Qbox parts later without being told. `--set framework=standalone` works for every module, and `test --framework none` runs it without one.
- **Natives by meaning**: `fivemforge native "make a car invisible"` finds natives whose name has none of these words, for some 590 wishes.
- **`api` says when it is unsure** and names the closest calls, in place of an answer about something else.
- **`plan`** leads a wish to the modules that make it, in English, German and Spanish.

**Repaired in scripts the forge makes**

- A name with a hyphen (`my-shop`) works in every template: tables, events and exports.
- Two places close to each other show one key at a time without a target script.
- Two scripts never take the same routing bucket for their own copy of the world.
- Shops refill, invoices are paid once, and a player's character name is shown, never the name of the account.

**To try in the game**

Places were checked against the map of the game, not walked to: they stand in `modules/<name>/config.lua`. Fights, animations and the feel of the minigames need a person.

### Pages, phone apps, games

**Pages**
- `new page <name> --kind <kind> --look <look>` (was `new ui`, which still works). Kinds: panel, tablet, shop, dialog, and new: inventory with drag and drop, records (police, medics, court), scoreboard, wheel, lock with five puzzles the server checks, toasts with progress bar and key hints, map of the city, signs on walls (price lists, opening hours, posters) that scripts and admins change while the server runs.
- Seven looks that differ in shape, letters and layout: `signs`, `glass`, `noir`, `terminal`, `paper`, `street`, `arcade`. The HUD also shows job, money, player number and a seat belt warning. HUD, loading screen, characters, podcast, emotes, `script --set ui=nui` and the character screen of `new framework` wear them too. `ui wear <look> --into <resource>` changes a finished page, `ui --look all` shows all seven first.
- One kit in `web/kit`: windows, lists, forms, tables, slots, wheel, charts, questions, toasts, sounds made by code, blur of the game behind the page (`glass.js`). Mouse, keyboard and controller in every page, 720p to 4K. React pages use the same style sheets.
- `ui icons <words>` finds line icons in English, German or Spanish, `ui icons add <name> --into <resource>` adds them. `ui map --into <resource>` puts the city map of your own game into a page. `vanilla icons <item>=<model> ... --out <folder>` makes item pictures from your own game.

**Phones**
- `new phone-app <name> --content chat|shop|dating`: one app for LB Phone, GKS Phone, Quasar Smartphone, YSeries, 17Movement, NPWD and src-phone, found at start, or with a phone frame of its own when none runs.
- `new phone-game <name>`: eight complete games (snake, runner, blocks, match three, cards, racing, shooter, quiz) with records the server checks, and duels by turns.
- `new arcade-game <name>`: the same games in a machine that stands in the world and shows the running game on its screen.

**Looking at pages**
- `ui --host lb|gks|qs|yseries|17mov|npwd|frame` shows an app inside that phone, `--scene beach|studio|street-day|street-night|<your screenshot>` puts another picture behind it.
- `ui --hz 60,144,240` compares the same moment at each picture rate; pages that draw all the time are compared without asking. 4K is part of the default sizes.
- New findings: letters cut off, focus rings cut off, holes in a window, contrast over a bright and a dark scene. New steps: `rightclick`, `touch`, `swipe`, `hold`, `down`, `up`, `pad`, `play`, `sound`, `drag ... to`.
- `--edition both` plays both browsers and names what looks different.

**`check`**
- `NUI-RATE`: something moves by a fixed step in every frame. `NUI-GAMEPAD`: the page asks the browser for the controller. `NUI-PARENT`: `GetParentResourceName()` in an app of a phone.

**Guides**: `ui-looks`, `ui-design`, `ui-map`, `ui-sound`, `phone-apps`, `games`.

**When you update**: pages made before keep working as they are. The old files `web/base.css`, `web/dom.js` and `web/fonts` are no longer written; `Config.Sign` became `Config.Accent`.

### Doors into the buildings of the game

**New for a user**

- `map open <x> <y> <z>`: stand before a wall of the game, copy your coordinates, get a door in it and a room behind. Without `--out` it is a plan: the building, the
  wall, the room that fits, the objects that go; `--picture wall.png` shows the wall with a red frame. With `--out` it is a resource. `--windows`, `--room 6x5`, `--width`,
  or rooms of your own with `--interior my.json`. `map open <resource>` builds it again after `interior.json` was changed.
- The opening goes through everything the building has: the model in every level of detail, dirt and lamps on the wall, all its collision files, the occluders, objects
  before the door in every copy of the map. The answer says for each of them whether it is open (`walked_through`).
- `map open ... --instance`: the classic kind, a room under the map with a key press at the door. `--private`: every player has it alone (routing bucket, set by the server).
- `map place <interior.json, resource or model> <x> <y> <z>`: puts it on the ground with the door where you want it; objects in the way go, a slope or a house in the way
  is said. `--replace` takes that house away.
- `map cut <x> <y> <z>`: only an opening, a window (`--sill`) or a passage, several at once, at any angle; also in a `.ydr` or `.ybn` of your own.
- `map cut <x> <y> <z> --house`: one house out of a row goes, near by, from afar and its collision, and the ground is closed.
- `map occluders <place or resource>`: finds what makes walls vanish while the camera turns, and writes the maps without it.
- `map view <resource> --world`: pictures of a map in the city around it: from outside, at the door, through it, inside, looking out, from far away.
- `map check` knows six more mistakes: COL-HI, COL-DOOR, MAP-OCCLUDER, MAP-FAR, MLO-GAP and MLO-ROOMBUDGET. MAP-TWIN knows every kind of copy (`hei_`, `lr_`, `apa_` ...).
- `"vanilla": "auto"` in a map finds and changes every map of the game that places what you take away. `map merge --out` joins the changes of a whole server.
- Tables: `data map-twins`, `interior-problems`, `interior-budgets`, `interior-rules`, `light-flags`, `bound-types`. Guide: `guide mlo-open`.

**Repaired**

- `map view` shows a whole storey from above; its edges were cut off.
- `map info` says the names of game models and parent maps instead of `hash_...`.

Needs: an installed GTA V Legacy (`vanilla index`), Blender for the pictures (`--world` takes about 6 GB of free memory).

Not seen in a running game yet: loading, the walk through the door, which copy of a map the game takes, sound.

### Interiors from one line or from a model

**New for a user**

- `map mlo --kind police_station --style modern --name abc_police --out <resource>`: a furnished building from one line. 8 buildings (police station, hospital with a
  lift, house with garage and terrace, nightclub with a basement, workshop, restaurant, bank, hideout), 44 rooms, 8 styles. `map kinds` lists them; words in German and
  Spanish work. `--wear 0.6` makes it old.
- In a description each room can have `"kind"` and `"style"`: furniture of the game goes in, ways and doors stay free, what found no place is said.
- `map mlo --from house.glb` (also fbx, obj, blend): finds rooms, doorways, windows and stairs in a model. Names (`room_bar`, `portal_bar_hall`, `door_1`) win over what it
  finds. Without `--out` it is a plan with a picture that says what is unsure.
- New doors by type: `glass_door`, `secure_door`, `cell_door`, `vault_door`, `lift_door`, `garage_door`, `big_garage_door`.
- `"lifts"`: rooms where E takes players to the next floor.
- Lamps: `tube`, `downlight` and `pendant` beside `panel` and `bulb`. Materials: `leather`, `fabric`, and the words `worn` and `filthy`. `lower`: another material on the
  lower part of the walls.
- `map edit` can also `flip_portal`, `move_portal`, `remove_portal`, `rename_room`, `room_box`, `remove_room`, hang a `light` that shines, and add an `occluder`. The last way
  into a room is not removed by accident; the floors of the collision get the new room numbers.
- `map occlusion <resource>`: echo of each room, the street muffled by walls and doors.
- `map budget <resource>`: each room beside the 391 interiors of the game, the heaviest models, what to make lighter.
- `map water <x> <y> <height> --pool 12x6 --out <resource>`: water to swim in, several places in one resource.
- Guides: `mlo-which` (which kind of interior do I need), `mlo-ready`, `mlo-from-model`; `mlo` and `mlo-edit` know the new fields.
- `plan` has eight new routes; wishes for a navmesh, road paths or terrain get the honest answer and what works instead.

**Better**

- Textures are painted once per PC: the first build with new materials takes longer, later ones seconds.
- `map check` no longer reports a hole in a doorway when two floors are a tenth of a millimetre apart.
- A material with a word too many is refused instead of read wrong.

Not made: navmesh (`.ynv`), road paths (`.ynd`), changes of the game's terrain, textures above 512 px, stairs that turn in one piece (a landing room between two stairs does it).

Not tested: everything that needs the game itself: loading, lifts, doors before a car, hearing the rooms, water inside of an interior.

For the documents: `docs/ARCHITECTURE.md`, maps: `ready` (by name), `furnish` and `floor` (what stands where), `rooms/*.json` (kinds, sets, styles, buildings), `brought` and
`blender/rooms.py` (from a model), `rework` (larger edits), `water`, `do/{kinds,sound,budget,water}`.

### Vehicles

- **Change a finished car**: `fivemforge vehicle edit <resource or .yft>` with `--lower 5cm`, `--track 3cm`, `--size 4.6` or `--scale`, `--wheels rim.glb`, `--remove boot`,
  `--part bonnet=scoop.glb`, `--extra 3=box.glb@0,-0.2,top`, `--paint bonnet=secondary`, `--bone siren1@-0.4,0.1,top`, `--glass bulletproof`, several at once. A car of the
  game, a bought one that is not escrowed, or one of your own. The answer names what was done and any difference nobody asked for; pictures before and after; `--undo` is the way back.
  `--script change.py` cuts, moves and paints with a few words of Python.
- **Tuning parts for the real tuning menu**: `fivemforge vehicle part <resource> ducktail.glb --slot spoiler` writes the model, its collision and detail levels, the kit, the id and the
  name in the menu. `--generate wing,skirts` draws lip, wing, race wing, splitter, skirts, roll cage and roof rack on the car itself. `fivemforge vehicle kit <resource>` lists them,
  `--remove` takes one out.
- **In the place of a car of the game**: `fivemforge vehicle replace police mymodel.glb`.
- **More than cars from a mesh**: motorbikes, trailers (with `--body`), boats, trucks with three or four axles.
- **Cars without a model**: `--body` sedan, coupe, hatchback, suv, van, pickup, truck, sports, muscle, supercar: each with its own shape, doors, seats and wheels.
- **Meshes without names**: `fivemforge vehicle model car.glb --picture parts.png` puts a number on every part; `--parts "#12=door_dside_f"` says what it is.
- **Second paint, dials, better far models**: `--paint2 <material>`; `--dials` puts the moving gauges of the game on your dashboard; far detail levels keep the outline, lamps
  and mirrors no longer turn into blocks; doors show inner sides; panes break; dents follow the shape of the body.
- **Handling in words**: `fivemforge vehicle handling <resource> --want "more grip, less top speed"`, in English, German or Spanish; it shows what it understood and the numbers before
  and after.
- **A workshop**: `fivemforge new mechanic workshop`: parts, paint, neon, window tint, plates, rims, extras, liveries, stance and engine, for Qbox, QBCore, ESX, ox_core and without a
  framework. Prices, place and owner are checked on the server; the work is kept under the plate.
- **New tables**: `fivemforge data vehicle-slots`, `vehicle-bones`, `vehicle-shaders`, `vehicle-paint-layers`, `vehicle-lamps`, `vehicle-dials`.
- **`vehicle check` finds more**: a detail level that is nearly empty, needles that stand still because `dashboardType` and the texture differ, tuning parts that hang beside the car,
  model files nothing names.
- **New guides**: `vehicle-edit`, `vehicle-tuning` (also number plates and armed vehicles).

Repaired: `vehicle new` took every car of a folder instead of the one it was asked for; gears were written as fractions; a mesh with vertex colours lost its paint and its glass.

Not in it: helicopters, planes and turrets from a mesh. A finished `.yft` of them works as before.

### Models, clothing, weapons, animations

**New**

- `asset export` and `asset import`: a model out of any `.ydr`, `.ydd` or `.yft` as glb, blend, fbx or obj, and back. Only what was changed is new; shaders, bones, boxes, detail levels and flags stay as they were.
- `asset change`: bigger, to a size in metres, thicker, moved, turned, mirrored or without a part, without a 3D program. Collision and levels follow.
- `prop spin`, `open`, `animate`, `scroll`, `film`: fans that turn, lids and drawers that open, machines as they move in Blender, pictures that run. The answer shows eight moments of the movement.
- `draw sign`, `camo`, `wear`: signs, neon, posters, logos, graffiti and stencils out of words, as a picture or a finished prop; camouflage without a seam; pictures made old.
- Guide `moving-props`; plan routes for all of it in English, German and Spanish.

**Repaired**

- `clothing model`: arms, gloves and sleeves were scaled to the wrong length; they are now measured from fingertip to fingertip, and what is already in place stays. Hats sit on the head and not over the eyes. A mesh without normals is smooth.
- `tattoo draw` shows the design on the real body of the installed game.
- `weapon new` puts the muzzle and the suppressor on the end of the barrel, in the file and in the check picture. Weapons with a palette show their colour in `asset view`.
- `anim info` no longer calls the clip of a prop an emote. `anim convert` sends a file without a skeleton to `prop animate`.
- `map prop` says when it leaves out an animation.

### Sounds and radio stations

- **An own station on the radio wheel of every car:** `audio radio new resources/night_fm ./music --label "Night FM"`, then `add`, `remove`, `update`, `list`. Songs, and folders called talk, ads and jingles; titles and artists; one programme for all players or shuffled by the game; the loudness of the game's own stations; read back and followed from the wheel to the samples. Guide `radio-stations`.
- **A talk show, a DJ or an advert from a text:** `audio radio talk resources/night_fm show.txt`. One line for each thing that is said, a voice described behind each name; spoken by a voice model on the computer or put together from recordings.
- **A picture on the radio wheel:** `audio radio icon resources/night_fm logo.png`, made in a copy of the person's own game files, and taken away with `--remove`. Not seen in a game yet.
- **Interiors that sound like one:** `audio room resources/my_mlo` gives each room its echo and writes the file that says which way sound takes through the doors.
- **Sounds that belong to a place:** `audio zone` (an area) and `audio emitter` (a point): always, now and then, or only at night, played by the game without a script. List, replace, `--remove`.
- **Own siren tones for a car:** `audio siren resources/patrol slow.wav fast.wav horn.wav`; engine, doors and the tones that were not given stay.
- **A radio in a shop, a club with a DJ, a music box:** `new speakers`, with stations of the game or own ones.
- **A web stream on the wheel:** `audio radio new resources/web_fm --silent --label "Web FM"` is a place on the wheel, `new radio <name> --set wheel=RADIO_WEB_FM` the page that plays there. The radio player also sounds dull through walls and car doors now.
- `audio play <anything>` prints the lines a script needs; `audio extract` gives sounds of a resource or of the own game as .wav.
- `audio check` follows zones, rooms and sirens as it does stations; `check` finds an interior that was moved or got other rooms after its sound was made.
- Bright sounds that suffer from the game's 4-bit coding are named with a remedy: `--pcm` stores them without it.
- Guide `place-sounds`; siren sound in `sirens-liveries`.
- `check` knows radio stations: a link that is missing, names the game does not find, no text for the wheel, too many stations on one server, very large downloads, and a settings file mounted as sounds, which is reported to crash.
- `audio info` reads banks with two channels, and takes a resource or a folder.
- Banks of the game that say they were encrypted can be written again; names of stations keep their capitals.
- A search for names of the game that looks for one kind is three times as fast; an empty search in an archive says what is near.

### check, boot, optimize, audit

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

### Servers, uploads, live work, crashes

**A server at a hoster: `fivemforge host`**

- `host push` remembers what it did. It rehearses the upload and its way back on this PC, uploads, reads everything back, writes the upload down and moves the tag `live` itself. The next `host push` needs no preparation.
- `host rollback` brings back the state before the last upload, or `--to <n>` any earlier one, byte for byte, with files that were new or deleted. `host history` lists every upload.
- `host sync` recognises old copies. When somebody uploads a folder from last month, his new lines come in and repaired bugs stay repaired. Nothing is written without `--apply`; `--accept` and `--keep` decide for single files.
- Files deleted in the project are put aside on the server instead of being ignored.
- `host plan` says whether a change can go up while people play. `host test` rehearses it; `host test ok` and `host test bad` note what you saw in the game.
- `host pack` makes a numbered archive of the changes for a partner who works without git.
- `host push --live` changes scripts and pages of a running server and keeps the same history.
- Dry runs change nothing any more: no saved address, no bookmark, no place in the panel's log.
- The old lines `server push`, `sync`, `connect`, `connections`, `disconnect`, `mailbox` and `deploy-plan` still work and name the new one.
- `--base /resources` works in Git Bash.

**A server that is ready, and admins**

- `server create myserver --framework qbox --ready` does everything but the licence key in about half a minute: folder, database with its tables, a job, a map (or what `--resource shop:myshop` names), git, the project file, and all tests with the real server program. Works with esx, qbcore, qbox and ox. A creation that breaks off leaves no half folder.
- `server admin add 1` (the number of the player) or `fivem:1234567` makes somebody an admin in the way the framework of the server asks for, at once and for good. `list` and `remove` belong to it.

**Save a file and see what comes of it: `fivemforge dev`**

- `dev myserver` starts what is missing and watches in the background. Every save is checked, the resource restarts, and `dev wait` answers with its errors: file, line and the line itself. A script that does not compile restarts nothing.
- `dev --host main` does the same on a rented server as a try. `dev stop` gives the server its own files back, also after a crash of the PC. Uploads wait until the try is over.

**Place things in the game: `/forge`**

- `/forge` in the chat shows what you look at and copies coordinates with one key. `/forge <model>` places a prop, a ped or a vehicle, `/forge zone <name>` a box, a ball or a point; the mouse moves it with a gizmo, the keys always work. Every step is saved, also across a restart.
- `live place apply --to config.lua --name props` writes the list between two marks of your file and touches nothing else; `--to map.json` puts it into a map.
- `live event <event> --args '[...]' --hostile` sends an event to your own server as a player, also with the values a cheater would try.

**Why it crashed: `fivemforge crash`**

- Reads the newest crash of FiveM on this PC, a dump a player sent, a log, or a server folder, and says in words what happened, whether it is the player's PC or the server, and where to look first. With `--server` it names the maps where the player stood.

**The next person or AI starts at once: `fivemforge project`**

- `project init` writes one `FORGE.md`: what the server is, the rules, how to test, how to upload. `project` gives it in 2 KB with what waits for an upload. `project decide`, `open`, `done` and `rule` add to it, `project check` finds what is no longer true and keys that must not stand there.

### Rules of the platform, money, proof, selling

**What the platform allows: `check --policy`**

- `fivemforge check <server> --policy` says which rules of Rockstar and Cfx.re the files touch: paid chances, selling money of the game, crypto, adverts, real brands in cars, clothes and textures, music of others, other games, names, the missing notice in a shop. Each row has the place, the rule in plain words, the document, its date and its link, and what people do about it. It is advice and never makes `check` fail.
- `--rule <id>` asks for one of them, `--pictures <folder>` puts the textures into a folder where a person can look for logos.
- `fivemforge data platform-rules`: all rules, read at the source on 2026-12-29. Guide `rules-and-listing`.
- `plan` says plainly that things of GTA VI do not belong into FiveM, and that characters which answer with a language model are not settled.

**What GTA V Enhanced cannot do today**

- `fivemforge check <resource> --edition enhanced` names what breaks there, with the way around it. `fivemforge data enhanced-breaks` is the table: what, since when, where it is said.

**Money: `fivemforge economy`**

- `economy <server>` reads pay, prices and what can be sold, also of frameworks it does not know: hours until a car, endless money, numbers that do not fit. As numbers and as a page with charts.
- `economy new my_economy.json` and `economy my_economy.json --days 180` play a design with invented players: money made and destroyed, rich and poor, who reaches which goal. Guide `economy`.

**Proof in the game: `fivemforge probe`**

- `probe golden` has a sample of every kind: a prop that falls, interiors in the open, behind a wall of the game and as an instance, a car with parts and a siren, a station on the radio wheel, sound, clothes, tattoo, weapon, animation, page. It walks through doors, drives, listens, and takes a picture of each on a test server.
- `probe read --out report` makes a page with the pictures and says what failed and why.
- Every answer that writes a game file has a line `proof`: a sample of this kind worked in the game, or `not proven in the game yet`. `probe proven` lists both. The list is empty until somebody has done the run.

**Ready to sell: `package --shop`**

- `fivemforge package <resource> --shop --store "Night Market" --license personal` writes the zip, README, INSTALL, SUPPORT and licence, the text of the store page, pictures of its pages and models, a cover, a short clip, a page with what was checked, and the steps that are left to you. It is read from the resource, in place of invented; gaps stand in square brackets. Nothing is uploaded. Guide `selling`.

**Ways to get the forge**

- Prepared, not published: one wheel with everything inside (`uvx fivem-forge`, `pipx install fivem-forge`), an entry for the MCP registry, and a workflow that publishes only when the owner starts it by hand. Steps: `docs/RELEASE.md`.

**The front page**

- A new README: one minute from a wish to a zip, an honest table of other tools, what is proven and what is not. `docs/GALLERY.md` has 24 things with the commands that made them; their sources lie in `docs/gallery/sources`. Pictures with furniture of the game are gone.

Not seen in a running game yet: the golden samples themselves, their pictures, and every measurement of the probe.

## 0.18.0 - 2026-12-29

Batch push manifests and shared-server route guidance: a multi-file push is reported as one batch manifest and one summary instead of one manifest per file, and shared-server guidance now says to use whichever route fits, inspect the live server first, and never treat a local copy as authoritative.

- **One manifest per multi-file push**: `server push` (dry-run, `--test`, real push, undo) and `server mailbox push`/`plan_push` return a single `manifest` for the whole batch: `format` (`fivemforge-push-manifest/1`), short `id`, `sha256` over the complete sorted batch, `root`/`target_root`, `count`, `total_bytes`, `paths`, `files` entries `{path, remote, size, sha256}` and a one-line `summary`. The default answer clips the display lists to at most eight entries with `not_shown` (count, bytes and `sha256` always cover every file); `--full` lists all. Dry-run and rehearsal show the same manifest as the real upload; `--undo` covers only the files it restores.
- **Batch-upload guidance for single-file routes**: `guide team-server` has a "One manifest for a multi-file push" section, and `guide existing-server`, `guide server`, the skill and the `team-server` intent say that panel `files/write` loops or other single-file uploads should build one manifest first (target root, paths, sizes, sha256), verify every file against it and report one summary. The panel activity log may still show one entry per written file; the manifest is the batch record, and a verification failure fails the batch under that one manifest.
- **Best route and shared-server authority**: `awareness.protocol` gains a first line to use whichever available route is best for the job (panel key, saved SFTP, direct address, `--test`); on a shared server inspect/sync the live server first and ask before overwriting or assuming because the local copy is not automatically authoritative. `guide team-server`, `guide existing-server`, `guide server`, the skill, the `team-server` intent matches/watch and guide keywords carry the same rule.
- **Faster panel path matching**: panel activity path matching uses a single candidate index pass instead of rescanning the tracked list per event, with an exhaustive comparison test in `tests/test_panel_matching.py` (4 tests).
- **Tests**: targeted `test_ship_to_server` (29), `test_mailbox` (12), `test_panel_activity` (34), `test_panel_matching` (4), `test_plan`, `test_guide_code`, `test_agent_contract` and `test_repo_hygiene` all green; full local offline gate 1,623 tests, 0 skipped, 0 failed, CI-minimal home gate 1,623 tests, 271 skipped, 0 failed.

## 0.17.0 - 2026-12-28

Team sync coverage, panel-only full scans, a live shared-server awareness pass, and CfxLua vector docs: `server sync --all` no longer depends on SFTP when a panel key works, reports ignored/untracked packs and binary assets instead of skipping them silently, and every sync answer carries an awareness summary for shared live servers.

- **Panel-key-only connections and full scans**: `server connect --panel <url> --panel-key-prompt --base /resources` now saves a valid connection with no SFTP `user@host`. `prerequisites` reports git repo, commit, `live` baseline tag, panel key/SFTP target, `file_sources` and `missing` (non-git folders get exact `git init`/`git commit`/`git tag live` steps). First and periodic full scans enumerate and download tracked candidates through the panel Client API (`files/list` recursively + signed `files/download`, with 8-worker parallel downloads for more than 24 files), fall back to SFTP when `files/list` fails and explain clearly when no SFTP target exists; `--no-activity` forces that full read. `panel.check`/connect report `panel_full_scan` readiness. Downloads have a 128 MB size guard (`MAX_FILE_BYTES`), gzip and error handling.
- **Coverage instead of silence for maps, clothing and server-only files**: `server sync --all` walks the server inventory (panel `files/list`, SFTP `ls -ln` when the local SFTP client reports its listing, or the local test folder) and returns `coverage.untracked_packs`, `server_only_files`, `skipped_changes`, `untracked_pack_counts`, `update_archives`, `included_untracked`, `periodic_full_check` (`hours`, `last_full_at`, `due`, `needed`), `next` and an `ai_checklist`. Ignored `[maps]`/`[clothing]` packs and new server-only resources are reported with a clear warning; `--include-untracked` (or `"include_untracked": true` in `.fivemforge.json`, validated boolean) compares them, including binary maps/clothing/audio files, and downloads new server files into the work copy. Untracked server changes are classified as `server_changed` rather than silently dropped. Incremental activity sync now classifies all upload paths under resources, including `.ycd`/`.png` assets, and reports untracked paths as skipped changes.
- **Live shared-server awareness pass**: every sync answer has `awareness`: git `head`/`branch`/`clean`/`dirty_count`/`dirty_files`, last five `recent_commits`, `live_tag` (`exists`, `commit`, `matches_head`), `server` state via a cheap panel `/resources` probe (`running`/`offline`/`unknown` with reason), `panel_activity` summary, `untracked_packs`, `skipped_ignored`, `skipped_binary`, `untracked_binary`, `binary_compared`, and a short `protocol` checklist; top-level `skipped_ignored`, `skipped_binary`, `dirty_files` and `recommend` make skipped/dirty files and the "run this pass first" advice visible. `guide team-server` has the full protocol (git status/commits/live tag, server state, activity since cursor, STATE/PLAN/owner notes, live DB/editor overrides, never overwrite concurrent edits, ask before upload/restart/console/DB, report ran/simulated/local-vs-live); `guide existing-server`, `guide server`, the `team-server` intent and the skill point to it.
- **CfxLua vector docs**: new `guide vectors` and expanded `guide lua` vectors section explain `vector()`/`vec()` 1-4 argument dispatch (1 -> number, 2 -> vector2, 3 -> vector3, 4 -> vector4), `vector2/3/4` and `vec2/3/4` first-class immutable values, no `vector1`, fields/swizzles/arithmetic/`#v`/`norm(v)`/`table.unpack(v)`, distance `#(a-b)`, `vector4` `w` heading convention, and explicit conversion to plain tables at JSON/NUI/SQL/event borders; `runtime-functions.json` gains `vector`, `vector2`, `vector3`, `vector4`, `vec`, `norm` rows and the `lua-vectors` intent routes agents there.
- **Tests**: `tests/test_panel_activity.py` grows to 34 tests, adding files/list inventory walk and download size limit, panel-only full scans and connect (CLI and API), ignored packs and `--include-untracked`, `files/list` fallback, SFTP inventory parsing, server-state probe, awareness output, config validation and prerequisite/migration messages. Full offline gate: 1,618 tests, 0 failed; `forge_mcp.py --check` green. Panel paths remain mocked; no live panel was exercised in this checkout.

## 0.16.0 - 2026-12-28

Fast `server sync --all` for teams sharing a hosted FiveM server: when the host has a Pterodactyl/Pelican-style panel (many rented hosts), the panel's Client API activity feed tells the forge which files changed and the panel's signed file download fetches only those, instead of reading every tracked file over SFTP each time.

- **Panel key and connection fields**: `server connect` gains `--panel URL` (the panel address or its `/server/<id>/activity` page), `--panel-server`/`--panel-id <id>`, `--panel-key <KEY>`, `--panel-key-prompt` (hidden input), `--panel-key-env <VAR>`, and `--panel-full-hours <H>`. The panel URL/server/hours can be shared in `.fivemforge.json` (single `sftp` block or a named profile); the key itself stays local in `.fivemforge/connections.json` (or `FIVEMFORGE_PANEL_KEY` / `PTERODACTYL_API_KEY` / `PELICAN_API_KEY`, or the named env var) and is never printed by `server connect`/`server connections` (`panel_key_saved` is shown). `server connect` writes `.fivemforge/.gitignore` (`*`) so the connections file is git-ignored, validates the key with one cheap `per_page=1` activity request and returns `panel_check` (`{"ok": true, "status": 200, ...}`), and on a missing/rejected key still saves the connection while returning exact setup steps in `panel_setup` (panel URL and Account → API Credentials menu, Client API key usually `ptlc_`, where it is saved, validation request, fallback command). `server connections` lists the panel fields without the key.
- **`server sync --all` uses the activity feed and panel file source**: the first run reads every tracked file over SFTP and records a timestamp/id cursor in local `.fivemforge/panel-cursor.json`; later runs read activity since the cursor (100 entries per page, Pterodactyl's oldest-first pages walked backward from the last page to the cursor; newest-first responses also handled), turn entries into paths (`server:sftp.write`/`create`/`delete` `properties.files`; `server:file.write` `properties.file`; `server:file.uploaded` `properties.directory` + `file`; delete/rename directory + files or `{from, to}`; directory events cover every tracked file below them; `/txData/<server>/resources/...` and `/resources/...` both normalized against tracked resources and `--base`), and read only those files plus locally changed files. On a real server those bytes come from `GET /api/client/servers/<id>/files/download?file=/<path>` followed to its signed `attributes.url` **without** the API key; the bytes are compared with the git baseline exactly as the SFTP scan does. A local `--test` folder and full scans still use SFTP. When the feed reports no changed tracked files, no SFTP session and no file download is opened.
- **Fallbacks and output**: missing key, HTTP 401/403/404, rate limit, network error, or a pruned/cleared activity log falls back to the full SFTP read without failing the sync; failures return `activity.fallback`, and key/auth failures attach `activity.setup`. If a panel file download fails, sync falls back to SFTP for that read and reports `activity.file_fallback`. The `activity` object shows `used`, `mode` (`full`/`incremental`), `panel`, `server`, `tracked`, `fetched`, `pages`, the `entries`/`paths`/`cursor` of incremental runs, and `source` (`panel`, `sftp` or `none`). Full scans still run every 24 hours by default (`--panel-full-hours` on connect or sync, `panel_full_hours` in `.fivemforge.json`/the connection; `0` disables the periodic check); `--no-activity` forces a full read now. Read-only `server sync --all` (`dry_run: true`) is the probe before building on the feed.
- **Guides and intents**: `guide team-server` documents the panel setup, hidden prompt, `git check-ignore` file, activity entry shapes, pagination, panel file source, measured probe numbers (about 21 s for 14 changed files from a 47-entry/63-path window and about 2 s for a no-change check vs minutes for the full 1,650-file SFTP scan), fallbacks, and `--no-activity`; `guide existing-server`, the `team-server` intent and the skill note the same. The general rule now in the guide: before rescanning everything, look for an existing change record (activity/audit log, cursor, mtimes), use a narrow changed-path path with a saved cursor, and keep the full scan as fallback/periodic verification.
- **Tests**: new `tests/test_panel_activity.py` (22 tests) covers panel URL/server parsing, activity paging in both orders, oldest-first backward paging, event path extraction (including uploaded, delete/rename and directory events), path matching against tracked candidates, cursor save/load, connect/listing/shared facts/env key, hidden prompt, git-ignore check, setup/check probes, signed-URL download without the key, incremental no-SFTP panel downloads, fallback on missing key/pruned log, periodic full check, and untouched cursor behavior. Total tests 1,606.

## 0.15.1 - 2026-12-28

Lessons from live emote tuning, prop placement and context lookups: placement geometry in `asset info`, flat `asset repack --out`, a live-tuning recipe, and three `context` blind spots closed.

- **`asset info` reports placement geometry**: each model, collision and archetype row now has `bounds_m` (`min`, `max`, `centre`, `size_m` in metres) and `axes`: the GTA V local frame (`+X` length, `+Y` width, `+Z` up; `[0,0,0]` is the model origin used by offsets and attachment), the measured `longest_axis`, `middle_axis`, `shortest_axis`, `extent_m`, `top_face` (`+Z`), `wheel_sides` (`+Y` and `-Y`) and a note on reading them. Collision rows gain `part_boxes`, each collision part's own `type`, `centre`, `size_m`, `min` and `max` (up to 128 parts; `--limit` caps the listed rows, `--full` shows the raw fields). The converter (`dotnet/rage/Inspect.cs`) now emits per-part boxes and `centre`/`size_m` on model and collision boxes too. New `guide assets` section "Place or attach a prop by arithmetic". Tests cover a crate model and a room ybn.
- **`asset repack --out` with several files is flat**: passing several explicit file paths writes each as `<out>/<name>`, as one file already did; a folder input keeps its subfolders, and duplicate basenames keep the folder tree so neither file overwrites the other. `guide assets` says so. Tested with two headerless files and a folder.
- **Live tuning recipe for animation props and particle effects**: `guide live-testing` has a new section: commit, hot push (`live restart <resource>` on the local server, or `server mailbox push --server . --since live --base /resources` through the mailbox; only resources whose files changed restart, Lua/JS/UI edits work with players online, streamed assets need 0 players), probe with read-only client Lua (`live lua --player` or `server mailbox client-lua <connection> <player>`) printing `GetEntityMatrix`, `GetPedBoneCoords`, offsets and particle handles/start coordinates, and check `git rev-parse live` and `server mailbox compare --since live` before trusting the live tag. Pointers from `guide animations` and `guide particles`.
- **`context` resolves `provide` aliases**: without `--exact`, a manifest `provide 'alias'` that only one resource declares is treated as an impact query on its owner, so callers of `exports['alias']` are found; several providers are reported under `ambiguous` instead of picking one, and `--exact` keeps a literal symbol search. Tested for unique, ambiguous and exact cases.
- **`context` follows Lua API aliases**: `local register = lib.callback.register` and `local await = lib.callback.await` (and other recognised APIs) are followed through their calls with scope handled; an alias that was reassigned or shadowed, or a call whose name argument is not a literal, is counted in `skipped.unresolved_calls`. `guide context` explains it. Tested with valid, reassigned and shadowed aliases.
- **`context` folds NUI URLs**: direct `fetch` and `$.post` URLs now accept template literals, `+` concatenation and adjacent static fragments, and follow locally constant host aliases declared from `GetParentResourceName()` (`const host = ...`, including guarded fallbacks; reassigned or shadowed hosts are ignored). Ordinary external URLs such as `https://example.com/...` stay excluded; path and line are kept, and existing helper forwarding still works. `guide context` describes the rules. Tested with all forms plus external, dynamic and reassigned-host negative controls.
- **Tests**: 1,584 total (5 added here).

## 0.15.0 - 2026-12-28

Saved SFTP logins per server, and `server sync` to bring server-side edits back with a 3-way merge — made for one developer with several servers and for several developers on the same server.

- **`server connect`, `server connections`, `server disconnect`**: save a named SFTP login per project in `.fivemforge/connections.json` (local, git-ignored). `server connect user@host --base /resources [--name prod] [--user alice] [--port 2222] [--info URL] [--note "..."] [--default]`; what is not given fills from the address, a shared `sftp` block in `.fivemforge.json` (single object or named profiles), `~/.ssh/config` (User, Port, HostName for the alias; the alias stays the target so its IdentityFile applies), then this PC's account name; port 22 and base `/resources` (noted in the answer) last. `--host` accepts a separate address; `--note` records whose server it is. The first saved connection becomes active; later ones can be made active with `--default`.
- **Push, mailbox, sync use the saved connection**: `fivemforge server push`, `server sync` and `server mailbox ...` with no address use the active connection; a saved name (`server push staging`) selects another; `--base`, `--port`, `--info` override for one run. An explicit `user@host` used in `server push` or `server mailbox` is remembered automatically after the first use (name from the host, port kept). Works on the `--test` SFTP rehearsal without a target.
- **`server sync [connection|user@host] [--since live] [--all] [--apply] [--test DIR]`**: one read-only SFTP session compares resource files against the git baseline (`since`, default `live`), the work copy and the server. Groups: `same`, `local_changed`, `server_changed`, `merged_clean`, `conflicts`, `only_local`, `missing_on_server`. Text files changed on both sides get a `git merge-file --diff3` three-way merge; clean merges and server-only changes are written into the work copy only with `--apply`. Conflicts (`--apply`) get `<<<<<<< local` / `||||||| base` / `=======` / `>>>>>>> server` markers and exit 1; before any write the old work copy goes to `.fivemforge/sync-backup/<stamp>/`, and every conflict's server bytes go to `.fivemforge/sync-theirs/<stamp>/`. Binary or both-added conflicts stay as the local file with the server copy saved. Default scope is the files this update would send; `--all` scans every tracked resource file (skips `server_owned`). `--since working` compares uncommitted work; deleted files and resources that exist only on the server are not listed.
- **Clear way out of a foreign change**: `server push` and `server mailbox` conflict answers now name `fivemforge server sync --apply` (and push adds it as `next`); the push/swift guidance and existing guides describe the sync-before-push flow.
- **Guides**: new `guide team-server` (connect rules, shared `.fivemforge.json` `sftp` block, sync groups and limits, conflict resolution, push/mailbox foreign-change flow); `guide existing-server`, `guide live-updates`, `guide production` and the skill note saved logins and `server sync`; new `team-server` intent and updated upload/mailbox recipes.
- **Tests**: new `tests/test_connections_sync.py` covers SSH config fill (user, port, HostName), shared single block, named profiles, OS-account fallback, switch/disconnect/missing connection, push auto-remember, sync classification and `--all`, clean merge, diff3 conflict markers with backup and server copies, and CLI sync/push through a saved connection against the local `sftp-server` rehearsal; `test_ship_to_server` expects the remembered port on the second push. Total tests 1,579.

## 0.14.2 - 2026-12-27

Lessons from putting a seamless interior into a building of the game: vanilla collision of the base and `hi@` ybn, solid collision primitives in `asset script`, and stale files after a rebuild.

- **`asset script` `cut` and `box` on collision primitives**: `cut` now removes a solid primitive (`Bound Poly Box`, `Bound Poly Capsule`, ...) whose whole box lies inside the opening and names one that crosses the opening (`... is a solid poly_box in the way and was not cut: remove or reshape it in the script`); it also drops meshes and BVH volumes it leaves empty, so cutting away a whole collision volume still exports. `box` on a `.ybn` whose chosen mesh is a solid primitive now adds a new `Bound Poly Box` beside it instead of appending faces to the primitive and stretching its bounds. Covered by a Blender test on converted house collision.
- **`vanilla building` lists `hi@` and `ma@` collision beside the base**: the block match in `_ybn_for` now strips the `hi@`/`ma@` prefix, so the high- and medium-detail ybn files of the same area are named with `name.ybn` instead of being left out. Tested.
- **`map mlo` rebuild removes stale room meshes even without a record**: with `--force`, untracked `stream/<name>_*` files of this build's own prefixes whose names the new build no longer writes (and that no other build owns) are removed too; other names stay. Covered by a test that deletes `.mapbuild.json` before a one-room rebuild.
- **Guides**: new `guide mlo-edit#inside-a-building-of-the-game` — `map check`/`map view` cannot see the game's own collision; override the base and `hi@` (and `ma@`) ybn under the same names; building collision is often `Bound Poly Box` solids; how `cut`/`box` treat them. `guide collision` and `guide maps` say the same; `guide mlo-edit` notes `h4_prop_h4_garage_door_01a` is an open dark frame and names solid garage-door props; `guide mlo` documents the rebuild cleanup.

## 0.14.1 - 2026-12-27

Lessons folded in from a busy roleplay server: a new font check, parameterised transactions in the SQL rules, and hard-won performance and live-testing guidance in the guides.

- **New check rule `FONT-WOFF2`**: a `.woff2` file whose header length (big-endian uint32 at offset 8) differs from its file size, or that has no `wOF2` header, is an error naming both numbers and how many bytes are short or too long. Truncated or text-mode font files make the browser refuse them (`Failed to decode downloaded font`, OTS parsing error); the fix is a binary copy or download, not padding. `guide ui` says to treat `.woff2`, `.ttf` and `.otf` files as binary.
- **`CLIENT-SQL` and `SQL-CONCAT` understand `MySQL.transaction.await`**: a transaction list of `{ query = '... ?', values = { ... } }` entries (literal, stored in locals, or mixed with raw statements) is read per statement, with each entry's `values` bound to its `?` placeholders. Client values inside parameterised entries are no longer reported as part of the SQL text; concatenated or `format`-built query text still is, and server-side concatenation inside a transaction is now a `SQL-CONCAT` too.
- **Guides from the lessons**:
  - `guide performance`: vehicle-pool pattern (sweep `GetGamePool('CVehicle')` every 600 ms, check distance before `GetEntityModel`, follow only the matching set every 300 ms, with an example), one shared scan per tick for several effect threads, small core exports (current job / job-filtered roster) instead of `GetPlayerData()` per target, and a staff dashboard section (compact roster, lazy tab data and catalogs, one `IN` query, lazy setup counts, hidden NUI panels skip DOM scans).
  - `guide state-bags`: per-player visuals through `AddStateBagChangeHandler` plus a 250 ms reconcile of only the ids that carry it and a 2–5 s `GetActivePlayers()` recovery sweep.
  - `guide characters` and `guide cameras`: start world streaming before the camera dive and fade (`RequestCollisionAtCoord`, `LoadInterior`, `NewLoadSceneStartSphere`), track a `sceneActive` flag so `NewLoadSceneStop()` always runs, hold `SetFocusPosAndVel` during the wait, pin/unpin the interior, `ClearFocus()` before fading in, preload previewed spawn spots, and log one F8 line only for spawns of 2 s or more.
  - `guide live-testing`: ask the tester to close and restart FiveM rather than relying on F8 `disconnect`/`connect`, which can hang on `Waiting for game to shutdown`.
  - `guide existing-server`: OpenSSH `sftp` reads `[category]` folders as globs — write `?maps?` or escape the brackets, keep literal brackets in local paths, and verify uploads by reading back and comparing sha256.
  - `guide testing-hard-cases`: proving idle work in the simulator — mock expensive natives, watch calls over 5–10 s, count shared functions only where `debug.getinfo(2, 'S').source` names the file, compare label order for scene-before-fade, and check `sim:errors()` because `pcall` can hide errors.
- **Installer on a Hermes-only PC**: `Install.ps1` finds Hermes through `%LOCALAPPDATA%\hermes` and installs the skill into `%LOCALAPPDATA%\hermes\skills`; detected agent folders (`.claude`, `.agents`, `hermes`) get their `skills` folder created when missing. With no agent folder at all it prints where the skill is and a Hermes MCP registration example (`python <root>\forge_mcp.py`). Covered by an installer test in a temporary home.
- **Blender LTS range named**: `setup blender` messages, the `blender` component description and `guide vehicle-model` now say the tested range for Sollumz 2.9.1 — Blender 4.2 to 4.5 LTS (4.5.10 LTS tested; 5.x untested) — instead of "4.2 or newer".
- **Podcast resume place kept while the seek lands**: the player's 5-second save clock starts when the page loads and a save reads the pending target while a seek is on its way, so a page that was open more than 5 seconds before a resume seek lands no longer writes position 0 and empties the episode's `0:04 / 0:16` label.

## 0.14.0 - 2026-12-27

Car sound parts, a podcast player, and a look at what a game car sounds like.

- **`audio engine` parts beyond the engine loops**: besides `idle`, `low`, `high`, `off` and the exhaust loops, the folder may hold `turbo.wav`, `induction.wav` and `gears.wav` (loops) and `dump.wav`, `pops.wav`, `startup.wav` and `shutdown.wav` (played once); aliases `dump_valve`, `exhaust_pops`, `transmission`, `gearbox`, `start`, `blowoff`, and `supercharger` / `blower` / `charger` for the turbo whine (the game has one forced-induction whine: its supercharged cars use the turbo upgrade sound for the supercharger). They go into `TurboWhine` / `UpgradedTurboWhine`, `InductionLoop` / `UpgradedInductionLoop`, `GearTransLoop` / `UpgradedGearTransLoop`, `DumpValve` / `UpgradedDumpValve` with `DumpValveProb` 100, `ExhaustPops` / `UpgradedExhaustPops`, `EngineStartUp` and `EngineShutdown`; `MasterTurboVolume` and `MasterTransmissionVolume` are zeroed when those parts are given and one-shot streams carry no loop point. The report lists `extra` and `others_from_like`. Read back, `audio check` and `check` clean; not heard in the game.
- **`audio car <model|part of a name>`**: prints a game car's sound settings: `engine_settings`, the car and engine values that differ from the usual ones, what the game plays now for each replaceable part (`sounds`), and what an engine upgrade changes (`upgraded`); part of a name lists matching cars with their engine settings; with no name it counts them and names examples.
- **New template `podcast`** (`fivemforge new podcast <name>`): a page for one listener built on the shared signs and locale parts. Shows and episodes come from `web/audio/` files or http(s) links; files are fetched once and played from memory so the bar can be dragged, links stream. The client script keeps each player's place in every episode, their speed and the last episode played in resource KVP. 15 second jumps, seek, volume, speed 0.75–2×, previous/next, auto-next at the end, keyboard and controller navigation, `/{{ident}}`, `open(show, episode)` and `close()` exports, a sample episode, en/de locales, seven simulator specs and a 46-step browser scenario (including resuming at the saved place and a run that fails when the saved place changes).
- **`live lua --file <path>`**: runs Lua code read from a file instead of quoted words; a missing file, an empty file and giving both are named errors.
- **Guides and plan**: `guide engine-sound` documents every optional part and `audio car`; `guide audio#music-and-radio` documents `new podcast`; plan intent `podcast`, `vehicle-sound` matches turbo, induction, blow-off valve, exhaust pops and gear requests and runs `audio car` first, `music-radio` matches custom radio stations; a route test guards all of them.

## 0.13.0 - 2026-12-27

Character creation: `ped from`, `ped head` and `ped compose` turn a textured body mesh, a custom head or a collection-local look into packed add-on ped resources, with preview sheets and a client helper.

- **`ped from <mesh.glb> --name --gender --out`**: one textured A/T-pose full-body GLB becomes a packed add-on ped: `<name>.yft` skeleton from the freemode ped of that gender, `<name>.ydd` fitted and weighted from the freemode head, torso, legs and feet with the game's three LODs, diffuse `<name>.ytd`, `<name>.ymt`, `peds.meta`, `fxmanifest.lua` and a six-view preview with two skinned poses. Flags `--pose auto|a|t`, `--weights-from`, `--scale`, `--move`, `--turn`, `--size`, `--format`, `--edition`. Broken GLBs, multi-object meshes and bodies over 250,000 triangles are refused before Blender starts. `clothing/model.py` gains the whole-body fit (`body` target, T-pose arm detection and lowering, weight references as a list of `.ydd`, `--move` applied last).
- **`ped head <head.glb|face.png> --ped male|female --out`**: a fitted head mesh or a UV-aligned face texture becomes a freemode head pack (`custom_head` collection) with `look.json` for compose and an eight-view preview. A texture reuses the indexed base head mesh and replaces only its diffuse; the neck seam, expressions and overlays remain for the game.
- **`ped compose <look.json> --out`**: resolves a freemode look by collection and local index (base game or custom packs in `packs`), writes `appearance.json` in illenium-appearance shape and `apply.lua`, draws a six-view contact sheet and with `--bake MODEL` builds a packed ped holding only the selected components and props (`<name>.ydd/.ytd/.ymt`, props in `<name>_p.ydd/.ytd`, `peds.meta`, `peds.json`). `--payload-only` validates the JSON without the game. `apply.lua` passes five simulator cases: collection-local component and prop variation, waiting for the head blend before features, hair tint and decorations, explicit prop clears and error paths before changing the ped.
- **Guides and plan**: new `guide ped-create` (look file, custom head, full body, the optional image and 3D route and what each route cannot do) and `guide peds#from-an-idea-or-an-image`, cross-linked from `guide clothing`; plan intents `ped-create`, `ped-head` and `ped-compose` route "make a new ped from an image", "turn my drawing into a ped", "bake a ped" and the like to the new workflow.
- **Baseline repairs**: both radio loops check elapsed time and wraparound, catching an intentionally mistimed second track; stable tags behind daily update feeds use a bounded one-page release lookup.

## 0.12.0 - 2026-12-27

Folded in the lessons handed to the forge: simulator mocks of object natives take tables, the client Window Watchdog is explained, the Legacy webpack builder is documented, and the tyre collider size native describes its value.

- **Test simulator**: a mock of a native with an object result (`GetGamePool`) takes a plain Lua table as its value or as a function's return; it is msgpack-packed across the host border (`sim/natives.lua`). `guide test-api` says so and notes that a client pool lists only entities within 424 m of the player ped.
- **Error table & guide**: `explain` knows the client Window Watchdog dialog `FiveM has stopped responding` with its suffixes `(DirectX query)`, `(NVIDIA drivers)`, `(script deadloop)` and the line `The game stopped responding for too long and needs to be restarted.`; `guide debugging#the-game-crashes` says how to read the dump first. It also knows the Node DEP0005 `Buffer()` deprecation warning from the old screenshot-basic resource and names its maintained replacement `screencapture`.
- **Legacy webpack builder**: `guide typescript#the-webpack-builder-on-legacy` explains when `[builders]/webpack` rebuilds a `webpack_config` resource (cache `cache/<resource>/<config>.json`; mtime, size, inode of the files webpack read), why a hand-edited `dist/` is overwritten by the next source change, and how to patch a bundled package in `node_modules` and `dist/`.
- **Natives**: `fivemforge native GetVehicleWheelTireColliderSize` now says the value is the tyre collider radius in metres (a few percent larger than the real wheel radius), not the diameter; description and return text are applied from `FIXES` on load and on build.

## 0.11.0 - 2026-12-27

Verified live-update recovery through one signed-in mailbox session, batch checks across UI/maps/audio/requirements, OneSync scope transitions, non-Lua `script_scope` reporting, and ACES filmic graphics preset.

- **Verified live updates (`server mailbox`)**:
  - One persistent mailbox session supports read-only comparison (pending changes, matching files, missing files, and foreign host edits), pinned-commit push (guarding against accidentally deploying a newer commit), recheck verification, and safe partial-upload rollback leaving concurrent host edits untouched (`mailops.py`, `mailqueue.py`, `guide live-updates`).
  - Shared planning rules keep `server deploy-plan` and `server mailbox push` aligned on refresh needs, including edited maps and clean no-change results.
  - Nested `capabilities server mailbox push` exposes just the flags for that subcommand.
- **Batch verification tools**:
  - `fivemforge requirements <path>` compares manifest `/server`, `/gameBuild`, `/onesync`, `/policy`, and `/native` constraints against `server.cfg` and supplied facts (`guide requirements`).
  - `fivemforge map routes <resource>` checks interior room and portal connectivity, unreachable rooms, and dead ends (`maps/routes.py`).
  - `fivemforge audio scan <path>` scans sound resources in batch for missing banks, broken dat54/rel links, and size limits (`audio/scan.py`).
  - `fivemforge ui` adds pixel-diff screenshot comparison (`uidiff.py`) flagging moved/changed regions cleanly.
- **Simulator & reporting**:
  - OneSync `playerEnteredScope` / `playerLeftScope` transitions fire symmetrically at the 424 m XY boundary on join, move, routing-bucket change, and disconnect (`sim/host.lua`, `sim/api.lua`, `sim/natives.lua`).
  - `boot` and `test` report `script_scope` when non-Lua scripts (JavaScript, C#, other) appear in the active plan, with bounded file lists and external test runner hints (`npm test`, `dotnet test`).
- **Graphics**:
  - Added `aces-filmic` preset (`forge_aces_filmic`) to `fivemforge graphics new` using Hable parameters (`a=0.32, b=0.175, c=0.073, d=0.2, e=0.012, f=0.469, w=9.9`) fitted to Narkowicz ACES filmic from `-6` stops to `9.9` (within both dark and bright game bounds, `0.07/255` worst / `0.03/255` mean sRGB error, mid-grey unchanged).
- **Discovery & hygiene**:
  - Added `requirements`, `audio scan`, and `map routes` to `knowledge/intents/` and kept `fivemforge guide` under 8,192 bytes.
  - Added short editing request benchmark (`tests/fixtures/agent_requests.json`, `tests/test_agent_requests.py`).

## 0.10.0 - 2026-12-26

Zero-restart live ops upgrade, batched SFTP transfers, empty-server live streamed asset push, `MapDataLoadedNode` hotspot scanner, and improved `plan` routing.

- `fivemforge server mailbox` and `forge-mailbox`:
  - Batched SFTP reads (`_fetch_many`) reduce push/verify round-trips from `2N + 1` to `3`, and `forge-mailbox` polling tightens from `500 ms` to `250 ms`.
  - `server mailbox push --undo` rolls committed changes back to `--since` live (noting new files left on the server).
  - `.fivemforge.json` `"co_dependents"` declares runtime co-dependents (e.g. `{"ox_inventory": ["my_shops"]}`) that restart together automatically on `mailbox push` and `mailbox reload`; `"full_restart_resources"` are now refused for live push.
  - Streamed assets (`.ydr`, `.ytd`, `.ydd`, `.yft`, `.ymap`, `.ytyp`, `.ybn`, `.ycd`, `.ymt`, `.awc`, `.rel`, `.ymf`, `.ypt`) are allowed to push live with `refresh` when **0 players** are online, and blocked before upload while players are connected.
  - New subcommands (and queue ops in `serve --queue`): `players` (id, name, ping, coords, bucket, staff flag), `convar <name> [value] [--replicated]` (refuses secret and startup-only convars), `reload <res...> [--refresh]`, and `client-shot <player> --out <file> [--width 1280]` (decodes and signs the image cleanly without base64 JSON output).
- `fivemforge server deploy-plan` now reports `live_push_ok`, `needs_refresh`, `needs_empty_server`, `recommended`, `live_push_blockers`, and `co_dependents`.
- `fivemforge map density <server|resources> [--near x y [z]] [--radius M]` scans overlapping `.ymap` `streamingExtents` to locate `MapDataLoadedNode` hotspots and oversized (>1,000 m) extents.
- `plan` intents expanded for live-ops (`hosted-mailbox`), `map density`, and short/common requests (`plan_eval.json`: `requests` 367/384 first, 382/384 top-4; `short` 251/253 first, 253/253 top-4).
- `guide existing-server` updated for the expanded `server mailbox` commands, `co_dependents`, and empty-server streamed asset live pushes.

## 0.9.1 - 2026-12-26

Guards and recovery for the FXServer `refresh` space-in-folder-name trap, conditional `refresh` on edit-only live pushes, and clothing/character restart guidance.

- `forge-mailbox` (`server.lua`):
  - `ops.status` now reports started resources containing spaces or `%20` in `spaced_resources`.
  - `ops.reload` runs `ExecuteCommand('refresh')` only when `refresh` is not `false` (skipping the `command.refresh` ACE check when no refresh is needed), returns `refreshed` and `recovered`, and restarts any previously started non-protected resource left in `stopped` or `uninitialized` state after `refresh` (checking both immediately and once more after the wait window).
- `fivemforge server mailbox push`:
  - Computes `needs_refresh` (true only when files are new or a manifest changed), passes `refresh` through to `ops.reload`, and skips `refresh` on edit-only pushes.
  - Before any push that needs `refresh`, queries `status`, merges local and remote `spaced_resources`, and refuses to upload while players are online (unless `--force`), naming the folders because a re-streaming map can crash nearby players.
  - Warns when pushing clothing, appearance, or character-creation resources to check for players still creating a character (no saved look yet) and wait before restarting.
- `fivemforge check` adds warning rule `RESOURCE-SPACE` for resource folder names containing spaces (not parent folders).
- `fivemforge survey` reports `spaced_resources` with `%20` / `refresh` guidance.
- `guide existing-server` documents space-named folders, conditional `refresh`, recovery after `refresh`, and clothing/character creation restart checks.

## 0.9.0 - 2026-12-26

Hosted-server SFTP mailbox mode, whole-interior MLO door extraction with live lock reconciliation, parallel single-target tests, and field-hardened reload/survey guards.

- `fivemforge server mailbox` drives a rented server over one persistent SFTP login with no open port, backed by the dependency-free `forge-mailbox` resource (`server mailbox init --out <resources>`).
  - Server polls `request.json` every 500 ms via `LoadResourceFile`, remembers the request id present at startup so restarts never replay old tasks, and writes `answer.json` via `SaveResourceFile`.
  - Operations: `status` (including `can_refresh` ACE check), `console` (ring buffer with key, webhook, database URL, password and public IP masking), `lua` (with `sql()` helper and traceback), read-only `sql` (`SELECT`/`SHOW`/`DESCRIBE`/`EXPLAIN`), staff-only `client-lua` and screenshot capture, `serve --queue <dir>` (guarded by exclusive `busy.lock` so concurrent agents cannot overwrite `request.json`), and `push` (remote conflict check, byte read-back verification, transitive dependent discovery via `dependencie`/`dependency`/`dependencies` plus snapshot-restart of stopped resources, 6 s default wait, silent-start-failure detection, console error scan, automatic rollback on error; refuses core/database/bridge resources and streamed assets).
  - Simulator adds `RegisterConsoleListener` support so console-monitoring resources can be tested offline.
  - Field-proven `Editing a live server` checklist added to `guide existing-server`.
- `fivemforge map doors <resource>` extracts every door entity of an MLO (`specialAttribute` 5–10, door flags, or `_door` names), classifies `swing`, `sliding`, `shutter` and `moving` (bollards/barriers/gates), computes world coordinates from the rotated MLO instance, attaches readable portal/room labels, keeps entity sets separate, and pairs swing/sliding double doors whose free bounding-box edges meet within 0.2 m with opposite headings (`--set`, `--out doors.json|door_catalog.lua`).
- `fivemforge recipe doorlock-sync` reconciles an extracted `DoorCatalog` against saved locks (unsigned 32-bit hash comparison, 1.2 m swing / 2.5 m moving-door tolerance for lowered bollards and shutters): previews `matched`, `missing`, `half` (including separate opposite-heading leaves 0.4 m apart), `doubled` and `stray` (review-only, never auto-deleted), reports `dominantSummary` (comparing category/group names trimmed while preserving raw spaces verbatim), applies missing locks live without restart, and supports `undo`.
- `fivemforge survey` warns (`ox_lib_warning`) when `ox_lib >= 3.43` runs alongside a custom core using `provide` for a known framework; `guide ox` and `guide custom-framework` document that `ox_enableUserSystem false` does not stop it.
- `fivemforge test` now runs multiple spec files of a single server/resource target in parallel (up to 4 lanes, largest first) and fails any spec file that runs 0 tests when no `--filter` is set.

## 0.8.0 - 2026-12-26

Discovery, cross-resource context and short-request routing improvements from agent workflow acceptance findings.

- `fivemforge capabilities` now derives `required`, `nargs`, `type`, `choices`, `aliases` and `action` directly from the real argparse parser declarations (sharing `populate_parser` with `cli.py`).
- `fivemforge capabilities <command> <action>` supports nested action lookup (e.g. `live place`, `vehicle new`, `add job`, `vanilla preview`, `population build`) with scoped examples and clear read-only errors for invalid paths.
- `fivemforge capabilities --full` adds `--offset` and `--limit` pagination; the MCP `fivemforge_capabilities` tool pages full results as structured JSON with `next_arguments` instead of returning truncated text, and preserves nested command paths.
- `fivemforge context` recognises guarded `GetParentResourceName()` browser fallbacks (including `window.GetParentResourceName`), scans `.ts`/`.tsx` files (leaving C# explicitly excluded), resolves local `@resource/file` imports under the consuming resource and side while counting unresolved/excluded/ambiguous/outside/missing imports in `skipped`, and adds `--offset` pagination with `matches.next`.
- `fivemforge plan` adds close-match uncertainty notes when alternatives are close, improves verb-aware routing (tracing/lookup vs creating, editing/restyling vs adding, server backup snapshots vs UI snapshots), prefers read-only discovery on close terse ties, and expands intent phrases across `change-impact`, `framework-call`, `server-backup`, `ui-restyle` and `ui-look`.

## 0.7.0 - 2026-12-26

Sounds and animations for roleplay: make them, time them, play them together. No sound was judged by ear, and nothing was seen in the game.

- `fivemforge audio make` makes sounds that do not exist yet: 143 ready ones (`audio presets`), or any in your own words. The sound models on your computer come first, through [AssetForge](https://github.com/SenjuWoo/AssetForge); without them a built-in synthesizer makes the ready ones.
- `fivemforge audio say "Hands up! (gasps) Not another step." --voice "a deep male voice"` speaks lines, with laughs, gasps and coughs between the words. Needs a local voice model.
- `fivemforge audio edit` cuts, joins and changes sounds: room, radio, telephone, pitch, loop and more. `audio info` says when a sound strikes and draws it.
- `fivemforge anim make` turns poses in words into an animation of your own, alone or for two people. 30 ready ones, from a clap to a handshake. It names every joint that is bent too far and every hand that does not reach.
- `fivemforge anim edit` changes and joins clips, also those of the game: cut, speed, mirror, hold, loop, the arms of one over the legs of another.
- `fivemforge anim timing` finds the moments in a clip where a foot lands or hands meet, and prints the line for the emote. `anim preview` films a clip with its sounds.
- Emotes play sounds in step with the movement, without network traffic: option `sounds` of `new emotes`, and `recipe emote-sounds` for a menu you already have.
- `fivemforge new roleplay-scene` puts several players, props, sounds, subtitles and a camera on one timeline that the server starts and ends.
- `check` finds a resource that restarts itself (`SELF-RESTART`): with the commands `restart`, `stop` and `ensure` the server can crash, and `StopResource` on itself does nothing.
- **Templates on a framework**: without a running framework they were meant to stop themselves, which no resource can. Now each call says which framework is missing.
- `explain` and `plan` know the full pool `MapDataLoadedNode` (too many maps in one place) and the setting for it.
- Tests: `sim:clip(dict, clip, seconds)` gives a clip its length, and `GetEntityAnimCurrentTime` runs along.

## 0.6.0 - 2026-12-26

- `fivemforge context <server> <name>` finds where an event, export, callback, command or NUI route is defined and called, with file and line, and which resources a change to one resource touches. `guide context`.
- `fivemforge live place <model>` lets the person on a development server move a prop into place with the keys or with commands, and saves the confirmed places as a file that loads again. `guide live-testing`. Run `live install` again for it. Not tried in the game.
- `asset check` names more than three missing models of one `.ytyp` in one line.
- `plan` finds these, and more short requests.

## 0.5.1 - 2026-12-26

Repairs in the models the forge writes. **Build props, interiors and weapons with see-through materials again**: `fivemforge asset check` names the files that need it.

- Cut-out, see-through and glowing materials of `map prop`, `map mlo` and `weapon` named a shader the game does not have (`cutout` instead of `default` with the preset `cutout.sps`). All 19 materials were compared with the shaders of the game and with 832 of its models. Only the files were examined, not what the game did with them. Clothing and vehicles were right.
- The field that tells which kinds of surface a level draws (`FlagsHigh` and its siblings) now holds what it holds in all 2,000 levels of the game's files that were compared. The number of models stood there, also in what Sollumz exports for `vehicle`, `asset script` and `asset lod`.
- `asset lod` puts new levels into the file and leaves the rest as it was. The high model, embedded textures, lights and collision came back changed before.
- `asset lod` keeps the levels and distances a model has. It moved the distances, filled up a medium level that leaves parts out on purpose, and could put a low level behind it that was several times as heavy. A new level that would not be lighter is not made now (`not_needed`).
- Two files of one name in different folders are two files in the output of `asset lod`; the second replaced the first. `asset script` refuses them.
- `asset lod` tears fewer holes and no longer eats decals, signs, glow and leaves: triangles that hang loose in game files are joined before thinning, the light comes from the original, the surface is measured against the original, and the answer names what could not be thinned. No vertex is thrown out of the outline of the level it is made from any more.
- `asset lod --med 0` works: the low level takes the free place of the medium one. One model that cannot be done is `skipped` and no longer stops a folder. `--max-tris` says when it could not be reached.
- `asset script` works on props with a single box or sphere as collision, and writing a collision that lists the same surface twice is no longer refused.
- `plan` leads to every command, and a test keeps it so. Nobody who began with `plan` learned of `ped find|view|scan`, `catalog`, most of `live`, `texture make`, `vehicle split` or `doctor`. New routes: who a ped is, what a server has, lining things up in the running game, getting the forge ready.
- `plan` understands more short requests ("who is this ped", "make my server look better at night", "door wont open").
- `server scan` tries more often when the server loses what it printed, which happens on a PC under load.
- `check` no longer fails when another program has its cache open, or when the cache is damaged.
- `asset lod`, `asset script` and `vehicle livery` give back a file for Enhanced when they got one. It was one for Legacy.
- `asset convert`, `asset optimize` and `texture set|remove` on one file take a folder in `--out`. They wrote a file without an ending.

## 0.5.0 - 2026-12-26

Server-side graphics and colour grading, model LODs, an optimization scorecard, and an audit of everything added since 0.2.0: server uploads, clones, catalog, clothing numbers, peds, maps and world lookups were repaired and got tests.

**Server-side graphics, colour grading, post-processing & HDR**
- Added verified GTA V build 3889 tables `timecycle-vars` (429 variables from `w_extrasunny.xml` / `timecycle_mods_1.xml`) and `visualsettings` (1,118 keys and stock float defaults from `visualsettings.dat`) via `fivemforge data`.
- Added `fivemforge graphics presets | new | check | inspect`: generates lightweight zero-idle-cost visual resources (`TIMECYCLEMOD_FILE` XML with 6 presets incl. `clean-rp` and Hable filmic `hdr-filmic`, `visualsettings.dat` loaded once via `LoadResourceFile` + `SetVisualSettingFloat`, `SetExtraTimecycleModifier` layering, `/visuals` KVP toggle, exports, and simulator specs).
- `graphics check` catches fake `data_file` types (`VISUALSETTINGS_FILE`, `WEATHER_FILE`, `FIVEM_LOVES_YOU_34359BR34`), XMLs in `stream/` that `files {}` does not list, `numMods` mismatches, unknown timecycle vars / `visualsettings.dat` keys with close-match suggestions, and extreme bloom/exposure/aberration/emissive values.
- Added `lint/graphics.py` (`VISUAL-SETTING-LOOP`, `TIMECYCLE-LEAK`, `TIMECYCLE-MOON`: `SetExtraTimecycleModifierStrength` is an old name of `EnableMoonCycleOverride`) and `fivemforge guide graphics` (what a server can grade, and that no PC version of the game has HDR output).

**Model LOD optimization, quality bars & hot-loop lint**
- Added `fivemforge asset lod <path> --out <dir> [--med 0.5] [--low 0.2] [--vlow 0] [--max-tris N]` (`blender/lod_build.py` + `assets/lod.py`) to generate missing LOD levels and/or cap high LOD triangles on `.ydr` drawables while preserving materials, UVs, `Colour0` vertex colours, and collision bounds.
- Added `fivemforge optimize <path> [--edition legacy|enhanced|both] [--deep]` scoring code, NUI, textures, models, and streaming (`A`–`F`) against concrete FiveM quality bars with ranked fix commands.
- Added `lint/perf.py` (`PERF-LOOP-NATIVE`, `PERF-LOOP-EXPORT`, `PERF-BROADCAST-LOOP`, `PERF-NUI-BACKDROP`) and `fivemforge guide optimization`.
- Added `knowledge/intents/graphics.json` so `plan` routes server-side graphics, HDR, colour grading, LOD, and optimization requests directly.

**Upstream pins & `map view` fixes**
- Adopted Qbox updates: `qbx_core v1.25.0`, `qbx_vehicles 53aca14310`, `qbx_garages 5215769ebf`, `qbx_vehiclekeys c756e1b24f`, `qbx` recipe `4947503966`; rebuilt `knowledge/frameworks/index.json` (0 added/removed symbols).
- Marked `sim-glm`, `sim-lua-cmsgpack`, `sim-lua-rapidjson`, `sim-msgpack-c`, `sim-rapidjson` and `ox-source` as `manual` in `upstreams.json` because they intentionally track `citizenfx/fivem` vendor submodules / the `ox_core v1.5.14` release tag commit.
- Fixed `map view` prop priority ordering (interior & closest props fetched within the 150-model cap), world-to-interior `--camera`/`--look` coordinate conversion (`camera_given_in`), stand-in occlusion box removal around the camera, and blank single-colour render warnings (`tests/test_view_camera.py`).

**Audit: servers**
- `server push` checks every file it would write, new ones included, before the first upload; it sends what is committed, refuses a broken `.fivemforge.json`, stops when git deleted files, takes a server that accepts connections for a running one, and names every file exactly (`cfg 1.lua` beside `cfg_1.lua`).
- `server devcopy --force` replaces only what an earlier run wrote; files changed in the copy are moved aside and named. Keys, passwords, rights and identifiers of real people stay out of the new `server.cfg`; the copy keeps the order and game build of the original.
- `server deploy-plan` handles bracketed folders in `server_owned`, work copies that are a part of a repository, deleted resources and untracked files. `restart_commands` stop what is gone.
- `server logs` stays below 8 KB; `live pins --clear` clears only what was saved; `live ui` says what it could not see; `live attach` and `live ped` are known to the resource in the game.
- `test --against` no longer calls it a fix when the old code only lacked a dependency of the present one: the old code now runs with the same neighbours (`ran_with_todays`), and `cannot_compare` names what is still missing.

**Audit: catalog, clothing and peds**
- Items, vehicles, weapons, jobs, blips and emotes are read from the parsed Lua instead of line patterns: entries over several lines, tables of all inventories, comments and strings.
- Clothing numbers follow the order in which the server starts its packs, also for packs split over several resources. Packs that are not started get no numbers.
- `STREAM-OVERSIZE` became `STREAM-SIZE`: it measures the memory a file asks for, not its size on disk. `STREAM-FILE` names empty or broken files.
- `ped scan` finds models behind `joaat`, `GetHashKey`, back-ticks, variables of any name and lists, with place and scenario; hashed part names of packed peds are resolved; wrong identities in the list were corrected.

**Audit: maps and world**
- `map refs` reads coordinates of every form (`vec3`, tables over several lines, bare rows, JavaScript, JSON), skips sizes, rotations and comments, names the smallest room, and lists the encrypted scripts it could not read.
- `map view`: the right copy of an interior that stands at several places, rooms by number or part of a name, scale of objects, object cameras that see their object, textures of parent dictionaries, no more white blobs inside trees.
- `vanilla at` and `vanilla building` find the ground under a roof and tell a yard on a slope from a roof; `building` lists real buildings instead of ground, plants and overlays. `vanilla view` shows real textures, rotation and scale.
- `vanilla preview` takes props, cars, weapons and peds in one call and names the command for the peds.
- `map edit` warns about what a change made worse (a doorway, another object, air below), not about everything that was there before. Two numbers in `at` find the floor by the furniture standing on it, never by lamps under the ceiling.
- `map merge` proposes the game's own file as the base when the game is indexed.

**Audit: everything**
- A picture the forge did not make is only replaced with `--force`, in every command that draws, takes a screenshot or writes a sheet to paint on. Pictures carry a mark that says who made them.
- Sheets of icons show PNG files without ffmpeg and texconv too, so also on Linux.
- `check` on one resource no longer fails when a value ends up in an export of a resource that was not asked for: it is reported at the call, with the place in the other resource.
- `check` on large servers is faster, and answers of the new commands stay below 8 KB.
- `CLIENT-NAN` accepts a guard in a dispatcher only when it really covers the value, the first and the last argument included (`nanguard.py`).
- `graphics check` finds modifier files whatever they are called; `optimize` counts a model it cannot read as an error instead of passing it.
- `plan` knows about 420 more ways to ask and has routes for uploading changes, copying a server and looking up a clothing number; short requests are part of the tests.
- Guides of the changed commands say what they do now.

## 0.4.0 - 2026-12-26

Ped identity and visual contact sheets, server NPC scanner, universal visual preview (props, vehicles, weapons, peds), expanded catalog with four new consistency checks, and live prop-attach / ped preview helpers.

**Ped identity, visual sheets & NPC scanner**
- `ped find [words] [--gender male|female|animal] [--group <word>] [--server <dir>] [--build <N>]` decodes GTA V ped prefixes, story/character names and stem roles into human-readable identities (`who`), gender, voice, walk, ped type and build, merging custom add-on `peds.meta` resources.
- `ped view <model...> --out sheet.png [--server <dir>] [--variant N] [--closeup]` renders a front 3/4 single-outfit PNG contact sheet for up to 16 packed or streamed vanilla and add-on peds.
- `ped scan <server> [query] [--build N] [--out sheet.png] [--range A-B]` scans server scripts for `CreatePed` and config ped references, attaches nearby coordinates and scenarios, checks validity and build requirements, and optionally renders a sheet.

**Universal visual preview**
- `vanilla preview <name...> --out sheet.png [--server <dir>]` now supports props, vehicles (automatically pulling `<name>.ytd` + `vehshare.ytd`), weapons (resolving `WEAPON_*` names to world models), custom server assets, and routes pure ped lists to the single-outfit ped renderer.
- Fixed square-tile label bar frustum math in `ped_sheet.py` and `prop_sheet.py` so labels sit cleanly inside the bottom edge with no clipping, and tightened camera distance for small weapon props.

**Expanded catalog & 4 new consistency checks**
- `catalog` and `ped scan` honor `.fivemforge.json` `"ignore_dirs"` (skipping backup/snapshot folders while still catching real duplicate resources).
- `catalog <server> emotes [query]` uses a fast streaming parser for `rpemotes-reborn` (`RP.*`) and `dpemotes` (`DP.*`) tables, extracting dict, clip, label, prop and bone.
- Added `catalog <server> peds [query]` and `catalog <server> blips [query]` (resolving sprite and colour IDs via bundled tables).
- `catalog <server> --check` adds four rules: `PED-UNKNOWN`, `SCENARIO-UNKNOWN`, `STREAM-OVERSIZE` (>12 MiB warning / >16 MiB error on `.yft`/`.ytd`/`.ydr`/`.ydd`), and `VEHICLE-KIT-CLASH` (duplicate non-zero `carcols.meta` kit/siren IDs across resources).

**Live prop-attach & ped preview helpers**
- `live attach <prop> [--bone PH_R_Hand] [--pos x y z] [--rot x y z] [--out shot.jpg] [--clear]` attaches a preview prop to a named or numeric ped bone in game (cleaning up on stop).
- `live ped <model> [--scenario WORLD_* | --anim "dict clip"] [--at x y z] [--out shot.jpg] [--clear]` spawns a frozen preview ped facing the player and optionally photographs it.

**Field fixes & server operations**
- `server logs` anchors MySQL error codes as uppercase `ER_[A-Z_]+` (stopping false errors on names like `border_`/`broker_`), keeps Legacy `Warning:` lines as warnings, joins entitlement failures with `Couldn't start resource`, ranks failed starts and script errors first, and returns a top-level `verdict`.
- `server deploy-plan` uses NUL-delimited `git diff --name-status --no-renames -z`, puts non-resource docs/tests in `not_for_the_server` (never staged), and marks added files in `new_files`.
- `server push <user@host> --base <dir> [--since live] [--info URL] [--undo] [--test <dir>] [--dry-run]` uploads changed resource files over one SFTP session with `git cat-file --batch`, whole quoted paths, `?` bracket globs in `get`, foreign-change refusal before writing, and byte-exact readback verification.
- `test --against <git ref>` exports `<ref>` with `git archive`, overlays current specs, runs both sides in parallel, and reports `fixed`, `regressed`, `unchanged_pass` (warning when green on both) and `still_failing`.
- Simulator `Citizen.InvokeNative` returns `PointerValue*` defaults (`0`, `0.0`, `vector3`) for defaulted natives instead of `nil`.
- `CLIENT-NAN` recognizes NaN/Inf guards inside outer callback dispatchers (`handlers[name](src, ...)`) while still checking fractions, negatives and permissions.
- Guides updated with inventory/shop atomic `Exchange` and concurrency rules (`inventory.md`, `shops.md`, `framework-design.md`), dispatcher NaN guards (`hostile-values.md`), `test --against` (`testing.md`), non-technical live-server workflows and SFTP panel uploads (`existing-server.md`, `production.md`).

## 0.3.0 - 2026-12-26

Server-wide clothing ID mapping and contact sheets, unified server catalog and consistency doctor, live in-game NUI inspection, and one-command dev cloning / safe deploy staging.

**Clothing ID mapping & sheets**
- `clothing id <query> --server <dir>` resolves global drawable IDs to collection/local (and back) across official DLCs, custom packs, and split-meta packs (where `.ymt` lives separately from `.ydd`/`.ytd` assets).
- `clothing catalog <server> [--ped male|female] [--slot <slot>] [--pack <name>] [--range A-B] [--out sheet.png]` lists global ID ranges, escrow state, thumbnail coverage, and renders numbered PNG contact sheets (decoding `.webp` thumbnails via `ffmpeg` or falling back to open `.ytd` swatches).

**Unified server catalog & consistency doctor**
- `catalog <server> [summary|items|vehicles|weapons|jobs|gangs|emotes|clothing|maps|sounds] [query]` indexes every major server table and asset type in one command, with labeled item-icon sheets (`catalog . items --out items.png`).
- `catalog <server> --check` runs six cross-resource checks: `ITEM-NO-IMAGE`, `ITEM-UNKNOWN`, `VEH-UNKNOWN`, `RES-DUPLICATE`, `STREAM-CORRUPT` (missing `RSC7`/`FXAP`/XML headers on `.ycd`/`.ymap`/`.ytyp`/`.ybn`), and `MIRROR-DRIFT` (copied modules listed in `.fivemforge.json` `"mirrors"`).

**Live NUI inspection & server workflows**
- `live ui list|shot|eval|errors [--page <text>] [--port 13172]` inspects a running FiveM client's live NUI pages over local CEF DevTools using the built-in WebSocket client.
- `server devcopy <src> --out <dest> [--link-streams] [--keep-encrypted]` creates a ready loopback dev server clone (skipping `.fxap` packs by default) with `forge-live` pre-installed.
- `server deploy-plan [repo] --since <ref|working> [--out <stage>]` groups git changes by resource, blocks `server_owned` files from staging, flags full restarts and client reconnects, and writes `DEPLOY.json`.

## 0.2.0 - 2026-12-26

World and building vision, multi-interior annotated MLO inspection, world-to-script cross-referencing, auto-vanilla ymap merges, server profiles, and hands-off in-game inspection.

**World and building vision**
- `vanilla building <x> <y> [z] [--server <dir>]` inspects buildings around a spot: owning `.ymap`, LOD/parent, `.ybn` collision, `*_occl_*` occluders, merged-block risk warning, starter interior fit envelope, free room below ground, and overlapping custom server interiors.
- `vanilla view <x> <y> [z] --out <dir> [--server <dir>]` renders N/S/E/W street-level views, overview, top ortho from the indexed GTA V archives (with neutral grey fallback for missing shared textures) plus a two-pass labeled `site_plan.png`.
- `vanilla preview <model...> --out <sheet.png>` renders a contact sheet of up to 16 vanilla props with a red `+Y` forward arrow (heading 0) and dimensions.

**MLO visual loop and safety**
- `map info`, `map view` and `map info --room` accept `--interior <name>` to select any interior in a multi-interior resource.
- `map info --picture --annotate` stamps `#N` object ids and a north arrow; `--refs <server>` overlays script coordinates inside the interior.
- `map view --annotate` projects occlusion-checked `#N` labels directly onto room and custom-camera renders; `--portal <id>`, `--object <id>` and `--camera x y z [--look x y z]` aim cameras at specific spots.
- `map edit` reports non-fatal `placement_warnings` when added or moved interior entities block a portal, heavily overlap another prop, or float above the floor.

**Scripts, conflicts and profiles**
- `map refs <server> [--interior <name>] [--near x y [z]]` scans scripts for world coordinates and maps them to server interiors and rooms.
- `map atlas <server> [query] [--picture atlas.png]` searches custom MLOs, vanilla interiors and zones in one place.
- `map merge` auto-fetches the vanilla `.ymap` when the game is indexed (falling back to `--vanilla <file>`), and detects duplicate `.ymt` scenario/meta clashes across resources.
- `test` and `boot` support `--scripts-only` (skipping pure asset packs and `.fxap` resources) and read optional server-root `.fivemforge.json` defaults (`scripts_only`, `skip`, `setup`, `framework`).

**In-game loop**
- `live look` raycasts from the player camera to report hit coordinates, surface normal, entity model, interior and room.
- `live shot --at x y z --look x y z` and `live orbit [x y z]` capture scripted camera angles and always restore the player camera.
- In-game `/pin <note>` saves screenshots with position, crosshair hit, interior and room metadata; `live pins [--clear]` writes them locally.

## 0.1.1 - 2026-12-25

First release. 0.1.0 is only a tag: after `Install.ps1` its Windows launcher did not find the program. Both editions, FiveM for GTA V Legacy (default) and for GTA V Enhanced.

**Look up**
- `plan` routes a wish in plain words to commands, guides and traps, takes a request with several parts apart and understands "not"; `guide`, `native`, `api`, `data`, `search`, `explain` and `vanilla` answer from pinned data and from the game installed on the PC: `vanilla at <x> <y>` tells what stands at a place, its doors, ground height and free room.
- `api` knows ESX, QBCore, Qbox, ox and ND_Core from their sources, and the calls of common dispatch, phone, banking, fuel, key, housing, clothing, clock and weather scripts.

**Scripts and frameworks**
- `new` creates resources, bridges, a framework of your own, joining queue and whitelist, character selection, radio, vehicle shop, population, loading screens and interfaces from templates that pass their own specs. Most of them run on ESX, QBCore, Qbox, ox_core and on the forge's own framework, which `server create --framework own` sets up with its libraries. `recipe` adds small tested parts to a resource, from a framework layer and usable items to prices that move, daily tasks, door locks and hit sounds.
- `test` and `boot` run resources without the game: FiveM's Lua VM and scheduler, simulated players, network, state bags, entity ownership, voice channels, database and the genuine framework sources. A whole server starts from its own `server.cfg`: convars, permissions, start order. `real` runs server scripts in the genuine FXServer without a licence key.
- `check` finds what does not work and what a client may not choose: numbers that are none, products that wrap around, prices, rows of other players, fractions as a slot or rank, doubled cart lines, made-up places, payouts that come twice, ranks and roles that anybody can write, missing dependencies, keys that players can read. Equal findings share one line, every finding of a script or manifest rule names its fix, and a single file can be checked.
- `surface` lists every way a client gets in, also through a framework's own register functions, usable items and named actions: who may use it (home-made permission checks included), what it reaches, which checks stand there and what it could not follow. `--spec` writes the test that tries the holes in the simulator.
- `audit` looks for backdoors. `port` moves a resource to another framework, `--to own` and `--map <file>` to one that is not known.
- `boot` brings players past a character screen (`--login`, `--setup`, `--type`) and counts what never ran.
- Windows and Linux, Python 3.10 to 3.14; the test engine builds with zig, clang or gcc and passes over a compiler that cannot.
- `ui` opens a page the way each edition does, plays scenarios and takes pictures, also of ox_lib's menus and dialogs.

**Game files**
- `map` (interiors, props, ymap edits), `vehicle` (handling, liveries, sirens, packs, merging), `clothing`, `ped`, `tattoo`, `weapon`, `audio`, `anim`, `particle`, `minimap`, `population`, `asset`, `texture`. What is written is read back and compared.
- `map mlo` names lights and objects outside their room, checks the floor, lists what each material became and says what it does not make (navmesh, sound occlusion). `map view` draws every storey with the props of the installed game, and of bought maps with encrypted models what is open: boxes for furniture, walls from the collision.
- `map edit` changes interiors and maps that exist, also those of others: objects, doors, light, entity sets, openings, rooms, their place. `map info --room` lists the objects of a room.
- `asset script` opens models and collisions in Blender, runs a Python script on them (`cut` makes an opening in a wall, `box` adds one) and compares what comes out.
- Generated emergency cars have a light bar and a siren setting; every livery gets a picture. Stripes of a livery run cleanly around rounded corners.
- `clothing body` gives measures, joints and the arms that fit a sleeve; `clothing view` shows a garment on the body of the installed game in all colours and says where skin comes through.
- `weapon` shows what a melee hit really takes and sets it; `asset repack` puts the container back around a game file that lost it.
- `probe` makes a resource that loads and measures its own assets in the real game.

**Servers**
- `server` creates, checks, starts, updates, backs up and restores a server folder; an update keeps the way back. A server started for a test listens on this PC only; one that others can reach needs `--public`.
- `survey` explains an existing server or a framework nobody documented: its core, player object, settings, tables with their writers, routing buckets and clashes. `--map` writes that down as a project map. `add` puts jobs, items, shops and vehicles into the framework's own files; `migrate`, `txrecipe`, `convert-props`, `db`, `live` and `profile` cover the rest of running one.
- `server add <server> <library>` brings a library with its dependencies in the right start order; `server backup --daily` sets up the daily copy.
- `package` checks a resource and zips it without development files and secrets. For a folder of resources it adds one INSTALL.md: start order, lines for server.cfg, and the entries, pictures and SQL that belong into other people's resources.

**For agents**
- One JSON document per command, short by default, with the next command in it; a small skill and five MCP tools over the same commands.
