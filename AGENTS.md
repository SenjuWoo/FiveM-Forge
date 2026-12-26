# FiveM-Forge

One command, `fivemforge`, that makes, checks, tests and ships anything for FiveM (GTA V multiplayer): scripts, frameworks, UI, maps and MLOs, vehicles and handling, clothing, weapons, sounds, whole servers. From this folder without an install: `fivemforge.cmd` (cmd, PowerShell) or `./fivemforge` (Git Bash, Linux, macOS).

## Start every task here

1. `fivemforge plan "<what you want>"` routes the request: commands in order, the guide to read, the traps.
2. Working on something that exists: `fivemforge survey <server or resource>` first.
3. `fivemforge doctor` when a command says something is missing; `fivemforge setup <component>` installs it.

`fivemforge capabilities` lists every command in one line, `fivemforge capabilities <command>` its options.

## The loop

| Step | Command |
|---|---|
| Look up, never guess | `native`, `api`, `data`, `search`, `guide <topic>`, `vanilla` (`building`, `view`, `preview`), `catalog`, `context` (who calls it) |
| Start from something that already passes | `new <template> <name>`, `graphics`, `vehicle`, `map` (`refs`, `atlas`, `merge`), `clothing` (`id`, `catalog`), `ped` (`find`, `view`, `scan`), `weapon`, `audio` |
| Find what is wrong | `check <path>`, `optimize <path>`, `audit <path>` for foreign code, `surface <path>` for what clients can reach |
| Run it without the game | `boot <path>` with players, `test <path>` for `tests/*_spec.lua`, `ui <path>` for screenshots |
| Look at it | the pictures `ui`, `asset view` and `map info` write |
| Understand an error | `explain "<text from the console or F8>"` |
| Try it on a server | `server`, `live` |
| Ship it | `package <path>` |

A task is done when `check` and `test` pass and you have looked at every picture. What only a game client can prove (feel, collisions in motion, loading in the game) you report as not tested.

## Rules

- FiveM changed a lot in 2026. Trust the forge over memory; what the forge does not know, look up at the source, and say so.
- The server decides. Clients send wishes, never amounts, prices, coordinates to trust or other players' ids. `fivemforge guide security`.
- Never invent a native, export, event or field. `native` knows the natives, `api` the frameworks and libraries, `data events` the events of FiveM, `search` all of it. What none of them finds does not exist, or belongs to a script that has to be read first.
- Two platforms: FiveM for GTA V Legacy (default) and for GTA V Enhanced. Where it matters, commands take `--edition`.
- The licence key of a server belongs to the person: it goes into that server's `secrets.cfg` by their hand.
- Asset tools read back what they wrote; a field they report as lost is lost.

## Output contract

- One JSON document on stdout, compact when piped. Nothing on stderr. No prompts, no windows.
- Exit codes: 0 ok, 1 findings, 2 bad input or a named failure, 3 forge bug, 130 interrupted.
- Failures are `{"ok": false, "error", "fix", "next", "exit"}`; `next` is the exact command to run next.
- Default answers stay below 8 KB; `--full` or `--limit` shows more. `--json` is accepted anywhere and changes nothing.
- `--help` and `--version` never act. Files are written only where you say, and never over files the forge did not make without `--force`.
- MCP hosts: `python forge_mcp.py` (stdio, opt-in) offers `plan`, `capabilities`, `doctor`, `run` and `look`.

## Unfinished: 0.7.0 (sounds, animations, timing)

Taking over the forge? The work in progress is on the local branch `wip/0.7.0-sounds-motions`, not on `main` and not pushed. Read `PLAN.md` from top to bottom first: the request, what works, what is known to be wrong, the next steps in order. Finish that before new creative changes. Sounds come from the person's local audio models first; the built-in synthesizer is the fallback. Remove this section with the release.

## Working on the forge itself

- Read `STATE.md`, `PLAN.md`, `docs/ARCHITECTURE.md` and the lessons in `lesson-inbox/` first. `DECISIONS.md` says why things are as they are.
- New command, rule, guide, template or data: a new file is found automatically; `docs/ARCHITECTURE.md` has the contracts.
- Start a fix with a failing test. `python tests/run_tests.py [module] [-k name]`; trust its exit code, not a shortened log.
- Judge each lesson on its merits, then close it with the bundle's `lesson.py done <file> --into "<file or commit>"` or `--into "rejected: <reason>"`. What you learn about another tool goes to its owner with `lesson.py drop <owner>`.
- A pin changes together with `upstreams.json` and `THIRD-PARTY.md`. Release steps: `docs/RELEASE.md`.
- Tracked text names only `SenjuWoo`: no machine paths, no other names. `tests/test_repo_hygiene.py` guards it.
