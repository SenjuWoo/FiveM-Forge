# FiveM-Forge

Make, check, test and ship anything for FiveM from the command line: scripts, frameworks, interfaces, maps and MLOs, vehicles and handling, clothing, weapons, sounds and whole servers. Built so that an AI agent can do the work without guessing, and just as usable by hand.

- **It runs your scripts without the game.** Resources start in FiveM's own Lua VM and scheduler with simulated players, network events, state bags, a MySQL database and the genuine ESX, QBCore, Qbox and ox sources. Specs send hostile input, disconnect players mid-purchase and check what is left in the database. `real` runs a server script, also in JavaScript or C#, in the genuine FXServer without a licence key.
- **It knows the platform as it is now.** Natives, framework functions, events, game data, console errors and guides, each checked against source or current documentation. Both editions: FiveM for GTA V Legacy and for GTA V Enhanced.
- **It builds the game files.** YTYP, YMAP, YDR, YFT, YTD, YBN, YMT, AWC and the metas, through headless Blender and a converter, and reads back everything it wrote to prove that nothing was lost.
- **It finds what will bite.** Exploitable events, wrong natives, missing files, duplicate ids, oversized textures, stale APIs, backdoors in downloaded resources. `surface` lists every way a client gets into a resource and which checks stand there.
- **It reads servers it has never seen.** `survey` finds the core of an unknown framework, its player object, tables, settings, start order and clashes, and can write that down as a map for the next person or agent.
- **It runs and looks after servers.** Create one from a recipe, start it, update its build, back it up and restore it, and drive a running development server.

Every command prints one JSON document with what was proven, what was not, and the next step.

## Install

Python 3.10 or newer. Nothing else is needed to start; compilers, Blender and data are fetched or found when a command needs them.

| | |
|---|---|
| Windows | run `START-HERE.bat`, or `powershell -ExecutionPolicy Bypass -File Install.ps1 -Setup` |
| Linux, macOS | `./fivemforge setup` in this folder, then put the folder on your PATH |

`fivemforge doctor` shows what works on your PC and the command that adds the rest. Tools, downloads and test servers stay in `.forge/` inside this folder. `Uninstall.ps1` removes the launcher and the agent skill.

## First steps

```
fivemforge plan "a tuner job for qbox with a tablet"
fivemforge new script tuner --set framework=qbox
fivemforge check tuner
fivemforge test tuner
fivemforge package tuner
```

`plan` takes any wish in plain words and answers with the commands, the guide to read and the traps. `capabilities` lists every command.

On a server that already exists, begin with `fivemforge survey <server folder>`: framework, start order, who calls whom, which resources clash. Then `check` for what is broken and `surface` for what players can reach.

## For AI agents

The contract is in `AGENTS.md`; the installer also copies a small skill for agents that load skills. Hosts that speak MCP can register `python forge_mcp.py` (stdio): five tools, `plan`, `capabilities`, `doctor`, `run` and `look`.

## What it does not do

- It does not start the game. What only a client can show is reported as not tested; `live` connects to your own test server for that.
- It does not contain game files, keys or licence keys, and it does not get around the platform's licence check. Your server key stays in your server's own `secrets.cfg`.
- The simulator with players runs Lua. JavaScript and C# are built, type-checked and started on the genuine server with `real`, but without players.
- It covers FiveM. RedM resources are recognised and left alone.

## Credits

The forge stands on work by the Cfx.re team, dexyfex (CodeWalker), the Sollumz team, the Overextended, ESX, QBCore and Qbox projects, and others. `THIRD-PARTY.md` lists what is bundled, what is downloaded at setup and under which terms. FiveM-Forge itself is MIT licensed and not affiliated with Rockstar Games, Take-Two or Cfx.re.
