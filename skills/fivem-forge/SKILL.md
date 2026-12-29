---
name: fivem-forge
description: Use for anything FiveM or Cfx.re - making, editing, fixing, reviewing or converting server resources and whole servers. Lua, JS/TS and C# scripts, ESX, QBCore, Qbox, ox_lib, ox_inventory, jobs, items, shops, NUI and HUDs, loading screens, MLO, ymap, ytyp, props, add-on cars, handling.meta, vehicles.meta, liveries, sirens, EUP and add-on clothing, peds, tattoos, weapons, sounds, emotes, server.cfg, txAdmin, fxmanifest, OneSync, state bags, exploits, performance, and FiveM for GTA V Enhanced. Not for single-player GTA V mods (gta-forge).
---
# FiveM-Forge

Use the `fivemforge` command, not memory: FiveM's platform and frameworks changed a lot in 2026.

1. `fivemforge plan "<the request>"` gives the route, the guide and the traps. `fivemforge survey <folder>` first when the server or resource already exists. `fivemforge context <server> <name>` before you change an export, event or callback.
2. Look things up: `fivemforge native`, `api`, `data`, `search`, `guide`, `vanilla`, `catalog`, `explain "<error text>"`.
3. Start from what already passes: `fivemforge new --list`; graphics (`new`, `check`, `presets`), cars, maps (`refs`, `atlas`, `doors`, `merge`), clothing, peds, weapons, sounds (`audio make`, `say`, `edit`, `car`, `engine`), animations (`anim make`, `edit`, `timing`, `preview`), `new radio` and `new podcast` have their own commands.
4. Prove it: `fivemforge check <path>`, `optimize <path> --deep`, `catalog --check`, `test`, `boot`, `ui`, `asset view`/`lod`, `live` (`look`, `orbit`, `pins`, `ui`, `attach`, `ped`, `place`), `server mailbox` (hosted SFTP bridge), and look at the pictures.
5. Ship it: `fivemforge package <path>`. Hosted server: `fivemforge server connect user@host --base /resources` (or panel-only `server connect --panel https://<panel>/server/<id>/activity --panel-key-prompt --base /resources`) once; then `server push`/`server sync --apply` need no address. Several developers: `fivemforge guide team-server`; run `server sync --all --dry-run` as awareness pass and read `awareness` (git dirty/recent commits, live tag vs HEAD, server state, activity, skipped ignored/binary), `prerequisites` and `coverage` (`untracked_packs`/`server_only_files`/`skipped_changes` for ignored maps/clothing/server-only resources), compare with `--include-untracked` or `"include_untracked": true`, keep update archives for `coverage.update_archives`, verify coverage and commit a baseline before retiring archives. A panel key alone handles sync (activity + `files/list`/`files/download`); SFTP is fallback. Non-git copies get git setup steps.

`fivemforge capabilities` lists all commands, `fivemforge capabilities <command> [action]` the options. Output is JSON; a failure carries `fix` and `next`. Exit 1 means findings, 2 bad input. `fivemforge doctor` says what is not set up.

If the command is not found, the launcher is in the forge's own folder (`fivemforge.cmd`); its `Install.ps1` puts it on the PATH.
