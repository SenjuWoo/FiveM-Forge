# Project map
Last verified: 2027-01-01 @ 0efcd404de81

Where things are and what to touch for a change. Every module in one line, with the contracts for new parts: `docs/ARCHITECTURE.md`.

## Entry points

| File | What |
|---|---|
| `AGENTS.md` | rules and the loop, read first, also through `CLAUDE.md` |
| `STATE.md`, `PLAN.md`, `DECISIONS.md` | what is true now, what is open, why it is as it is |
| `fivemforge`, `fivemforge.cmd` | the command line from this folder, without an install |
| `forge_mcp.py` | the same as an MCP server |
| `Install.ps1`, `Uninstall.ps1`, `START-HERE.bat`, `start-here.sh` | the installer for a PC with nothing on it |

## File map

| Folder | What |
|---|---|
| `src/fivemforge/commands/` | one module per group of commands: arguments and dispatch only |
| `src/fivemforge/` | the engines behind them |
| `src/fivemforge/sim/`, `native/` | the offline FiveM: Lua side and its host program |
| `src/fivemforge/lint/` | the rules of `check` |
| `src/fivemforge/server/` | local and rented servers, uploads, logs |
| `src/fivemforge/preflight/` | which test a change needs before the upload, and the local test server |
| `src/fivemforge/ui/` | the page player |
| `src/fivemforge/knowledge/` | guides, routes, error texts, recipes, data |
| `src/fivemforge/templates/` | what `new` writes |
| `dotnet/`, `src/fivemforge/blender/` | converters for game files, Blender scripts |
| `tests/` | one `test_*.py` per subject, `quality.py`, `bench.py`, `fixtures/` |
| `skills/`, `.claude-plugin/`, `bin/` | the forge as a skill and a plugin |
| `tools/` | `checksums.py`: one hash per repository the forge fetches |
| `docs/` | architecture, release, gallery, licences beside it in `licenses/` |
| `README.md`, `CHANGELOG.md`, `CONTRIBUTING.md`, `SECURITY.md`, `LICENSE`, `THIRD-PARTY.md` | what visitors read |
| `QUALITY.md`, `WORKSPACE_OWNERSHIP.md` | scores with their proof; which file owns what |
| `pyproject.toml`, `setup.py`, `MANIFEST.in`, `server.json`, `uabs-companion.json`, `upstreams.json` | package, MCP registry, starter bundle, pinned sources |
| `lesson-inbox/` | findings of other projects that wait for a decision |

## Wiring

| From | To |
|---|---|
| `src/fivemforge/cli.py` | `src/fivemforge/registry.py` finds the command in `src/fivemforge/commands/`, which calls an engine and returns one JSON answer |
| `plan` | `src/fivemforge/knowledge/route/` picks an area and a card, `src/fivemforge/knowledge/intents/` holds the steps |
| `explain` | `src/fivemforge/knowledge/errors/*.json`; with `--good` `src/fivemforge/server/logcompare.py` |
| every command in a project with a server | `src/fivemforge/cli.py` asks `src/fivemforge/server/looked.py`; `src/fivemforge/server/sync.py` writes the look down |
| `test`, `boot`, `compare`, `check --run` | `src/fivemforge/staging.py` builds the server, `src/fivemforge/simrun.py` runs `src/fivemforge/sim/main.lua` |
| `missing` | `src/fivemforge/missing.py` compares a new thing with its kind, read through `catalog.Index` |
| `server create`, `server start`: same game build as live | `src/fivemforge/server/samegame.py` writes its block into the server.cfg of a server on this PC |
| `preflight`, `host plan` | `src/fivemforge/preflight/steps.py`; it keeps the results in a file of the project it tests, the part in the game is `src/fivemforge/live/forge-preflight/` |
| `host push`, `rollback`, `push --live` | `src/fivemforge/server/transfer.py` or `src/fivemforge/server/mailbox.py`, both ask `src/fivemforge/server/others.py` about the work of other people |

## Commands

| Command | Does |
|---|---|
| `python tests/run_tests.py [module] [-k name]` | tests; without a module all, about 11 minutes |
| `python tests/quality.py --types` | limits of the code |
| `python tests/bench.py --write` | how many planted bugs `check` finds |
| `python tests/test_route.py --misses` | which requests `plan` sends the wrong way |

## Edit here

| You want | Go to |
|---|---|
| a new command | a decorated function in `src/fivemforge/commands/`, found automatically |
| a new rule | a module in `src/fivemforge/lint/` with cases for `tests/bench.py` |
| a new answer to an error text | a row in `src/fivemforge/knowledge/errors/` |
| a new way for a wish | a route in `src/fivemforge/knowledge/intents/`, its card and its area in `src/fivemforge/knowledge/route/` |
| a new guide | a file in `src/fivemforge/knowledge/guides/` |
| a release | `docs/RELEASE.md` |
