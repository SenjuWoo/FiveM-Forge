# FiveM-Forge

One command, `fivemforge`, that makes, checks, tests and ships anything for FiveM (GTA V multiplayer): scripts, frameworks, UI, maps and MLOs, vehicles and handling, clothing, weapons, sounds, whole servers. From this folder without an install: `fivemforge.cmd` (cmd, PowerShell) or `./fivemforge` (Git Bash, Linux, macOS).

## Start every task here

1. `fivemforge plan "<what you want>"` routes the request. Write it in English, one wish for each call, and name the thing and what should happen. `kind` says what the answer is: `do` the steps in order; `choose` the line that fits; `ask` the person the question; `gap`: no tool makes it, say so.
   `plan "<wish>" --start <folder>` keeps the steps there, and `fivemforge next` says what is done and what comes now, also for another model on another day.
2. Working on something that exists: `fivemforge survey <server or resource>` first.
3. A server that lies at a hoster: `fivemforge host sync --all` before you change anything. Others may work on it. Answers carry `server_first` while this is due.
4. `fivemforge doctor` when a command says something is missing; `fivemforge setup <component>` installs it, `doctor --fix` repairs the forge itself.

`fivemforge capabilities` lists every command in one line, `fivemforge capabilities <command>` its options.

A word you do not know, or an idea of which you want to know how it is made, how hard it is and what it costs: `fivemforge atlas "<word or idea>"`.

## Understand first, then build all of it

The person brings an idea, you do the work (`guide from-idea`): mean what they mean; look how *this* server does it and use its own menus, phone and pictures; after a new car, item, weapon, job, gang or emote `missing <name> <server>` until `ok`; make it quick to try. Say in one line what you decided yourself.

## The loop

| Step | Command |
|---|---|
| Look up, never guess | `find "<what it looks or sounds like>"`, `native`, `api`, `data`, `search`, `guide <topic>`, `vanilla` (`building`, `view`, `preview`), `catalog`, `context` (who calls it) |
| Start from something that already passes | `new <template> <name>`, `graphics`, `vehicle`, `map` (`refs`, `atlas`, `merge`), `clothing` (`id`, `catalog`), `ped` (`find`, `view`, `scan`), `weapon`, `audio` |
| Find what is wrong | `check <path>`, `optimize <path>`, `audit <path>` for foreign code, `surface <path>` for what clients can reach |
| Run it without the game | `boot <path>` with players, `test <path>` for `tests/*_spec.lua`, `ui <path>` for screenshots |
| Lose nothing in a rewrite, a clean-up or an update | `compare <path> --old <commit or old folder>`: commands, keys, events, tables and settings that are gone |
| Look at it | the pictures `ui`, `asset view` and `map info` write |
| Understand an error | `explain "<text from the console or F8>"`; it worked before: `explain <bad log> --good <good log>` |
| Try it on a server | `server`, `live` |
| Is it tested enough to go live | `preflight`, then `preflight run`, `start`, `read` |
| Ship it | `package <path>` |

A task is done when `check` and `test` pass and you have looked at every picture. What only a game client can prove (feel, collisions in motion, loading in the game) you report as not tested.

## Rules

- FiveM changed a lot in 2026. Trust the forge over memory; what the forge does not know, look up at the source, and say so.
- The server decides. Clients send wishes, never amounts, prices, coordinates to trust or other players' ids. `fivemforge guide security`.
- Never invent a native, export, event or field. `native` knows the natives, `api` the frameworks and libraries, `data events` the events of FiveM, `search` all of it. What none of them finds does not exist, or belongs to a script that has to be read first.
- Two platforms: FiveM for GTA V Legacy (default) and for GTA V Enhanced. Where it matters, commands take `--edition`.
- **A server that others work on, too:** `fivemforge host sync --all` before you begin and before you upload. Upload only with `host push`: it reads the server first and stops when somebody else changed the same files or files beside them. No other SFTP program and no panel upload past it, no `--force` before the person who made the change was asked. `fivemforge guide team`.
- The licence key of a server belongs to the person: it goes into that server's `secrets.cfg` by their hand.
- Asset tools read back what they wrote; a field they report as lost is lost.

## Output contract

- One JSON document on stdout, compact when piped. Nothing on stderr. No prompts, no windows.
- Exit codes: 0 ok, 1 findings, 2 bad input or a named failure, 3 forge bug, 130 interrupted.
- Failures are `{"ok": false, "error", "fix", "next", "exit"}`; `next` is the exact command to run next.
- Default answers stay below 8 KB; `--full` or `--limit` shows more. `--json` is accepted anywhere and changes nothing.
- `--help` and `--version` never act. Files are written only where you say, and never over files the forge did not make without `--force`.
- MCP hosts: `python forge_mcp.py` (stdio, opt-in) offers `plan`, `capabilities`, `doctor`, `run` and `look`.

## Working on the forge itself

- Read `STATE.md`, `PLAN.md`, `PROJECT-MAP.md`, `docs/ARCHITECTURE.md` and the lessons in `lesson-inbox/` first. `DECISIONS.md` says why things are as they are.
- New command, rule, guide, template or data: a new file is found automatically; `docs/ARCHITECTURE.md` has the contracts.
- Start a fix with a failing test. `python tests/run_tests.py [module] [-k name]`; trust its exit code, not a shortened log.
- Judge each lesson on its merits, then close it with the bundle's `lesson.py done <file> --into "<file or commit>"` or `--into "rejected: <reason>"`. What you learn about another tool goes to its owner with `lesson.py drop <owner>`.
- A pin changes together with `upstreams.json` and `THIRD-PARTY.md`. Release steps: `docs/RELEASE.md`.
- Tracked text names only `SenjuWoo`: no machine paths, no other names. `tests/test_repo_hygiene.py` guards it.
