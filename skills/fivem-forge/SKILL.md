---
name: fivem-forge
description: Use for anything FiveM or Cfx.re - making, editing, fixing, reviewing or converting server resources and whole servers. Lua, JS/TS and C# scripts, ESX, QBCore, Qbox, ox_lib, ox_inventory, jobs, items, shops, NUI and HUDs, loading screens, MLO, ymap, ytyp, props, add-on cars, handling.meta, vehicles.meta, liveries, sirens, EUP and add-on clothing, peds, tattoos, weapons, sounds, emotes, server.cfg, txAdmin, fxmanifest, OneSync, state bags, exploits, performance, and FiveM for GTA V Enhanced. Not for single-player GTA V mods (gta-forge).
---
# FiveM-Forge

Use the `fivemforge` command, not memory: FiveM's platform and frameworks changed a lot in 2026.

0. A server at a host that others may work on: **before you change anything**, `fivemforge host sync --all` (`--apply` takes their changes in). Answers carry `server_first` while this is due; do what it says first. A password for sftp is typed by the person.
1. `fivemforge plan "<the request>"` gives the route, the guide and the traps. Write it in English, one wish for each call: the thing and what should happen. `kind` is the answer: `do` the steps, `choose` a line, `ask` the person, `gap` no tool makes it. `--start <folder>` keeps the steps, `fivemforge next` goes on. `fivemforge survey <folder>` first when the server or resource already exists. `fivemforge context <server> <name>` before you change an export, event or callback.
2. Look things up: `fivemforge native`, `api`, `data`, `search`, `guide`, `vanilla`, `catalog`, `explain "<error text>"`.
3. Start from what already passes: `fivemforge new --list`; graphics (`new`, `check`, `presets`), cars, maps (`refs`, `atlas`, `doors`, `merge`), clothing, peds, weapons, sounds (`audio make`, `say`, `edit`, `car`, `engine`), animations (`anim make`, `edit`, `timing`, `preview`), `new radio` and `new podcast` have their own commands.
4. Prove it: `fivemforge check <path>`, `optimize <path> --deep`, `catalog --check`, `test`, `boot`, `ui`, `asset view`/`lod`, `live` (`look`, `orbit`, `pins`, `ui`, `attach`, `ped`, `place`), and look at the pictures. Changed something that worked: `fivemforge compare <path> --old <commit or old folder>` names what is gone; `explain <bad log> --good <good log>` names what is new in the log.
5. Ship it: `fivemforge package <path>`. A server at a host: `host connect` once, then `host sync --all` (what others changed there), commit, `host plan`, `host test`, `host push`, and after a try in the game `host test ok` or `host rollback`. Look at the server before you write to it: the copy on this PC is not automatically the right one. `host push` looks by itself and stops when somebody else changed the same files or files beside them: take that in, never go around it with another program or `--force`. `fivemforge guide hosted-server`, several people: `fivemforge guide team`.

`fivemforge capabilities` lists all commands, `fivemforge capabilities <command> [action]` the options. Output is JSON; a failure carries `fix` and `next`. Exit 1 means findings, 2 bad input. `fivemforge doctor` says what is not set up.

Command not found: `fivemforge` lies in the forge's folder (plugin: two above this one); `fivemforge install` puts it on the PATH.
