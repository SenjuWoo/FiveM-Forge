---
title: server.cfg: order, settings, protection
summary: How the server reads server.cfg, which settings are current on Legacy and Enhanced, and the ones old guides still list
group: server
keywords: server.cfg, convar, set, setr, sets, exec, onesync, game build, slots, pool size, entity lockdown, strict mode, rate limit, config
---
`fivemforge check <server>` tests server.cfg and every file it executes. `fivemforge server setting <name>` says what a setting does, its default and whether it still works; without a name it lists the useful ones.

## How it is read

- From top to bottom, once, at the start. A resource reads its settings when it starts, so settings stand above `ensure`.
- `set` is for the server, `setr` also goes to every client, `sets` is published in `/info.json`. Never `setr` or `sets` for a password, key or webhook.
- `#` and `//` start a comment. A `;` ends a command **also inside a comment**: `# old; ensure test` starts `test`. `check` reports it as CFG-COMMENT.
- Values with spaces stand in double quotes. The last line for a name wins, and names ignore capital letters.
- Legacy says nothing about a misspelled line. `check` does.
- `exec secrets.cfg` runs another file at that place.

Start order: settings, then libraries and database (`oxmysql`, `ox_lib`), then the framework, then what builds on it, your own last. `ensure [folder]` starts a whole category. `dependency` lines in the manifests put the rest in order.

## Current settings

| Setting | Note |
|---|---|
| `endpoint_add_tcp`, `endpoint_add_udp` | same port in both; `127.0.0.1` means this PC only |
| `sv_maxClients` | up to 48 free; 10 or fewer also stream custom clothing, 8 or fewer allow local evaluation |
| `sv_master1 ""` | keeps the server out of the list |
| `set onesync on` | the default. Current server programs refuse the line with a warning; leave it out |
| `sv_enforceGameBuild` | which game content loads, up to the newest DLC. Leave it out for the newest. `check` knows the valid builds; Enhanced always runs the newest |
| `increase_pool_size "TxdStore" 5000` | more room for streamed files. The number is what is added. Clients refuse more than the official limit: `fivemforge data pools` |
| `resources_useSystemChat` | the chat ships with the server. A folder named `chat` is skipped unless this is `false` |
| `sv_playersToken` | opens the real data of `/players.json` to whoever sends it. A secret |
| `con_addChannelFilter script:name drop` | silences one noisy channel of the console |

Name, description, tags, banner, icon and language of a listed server are set at https://portal.cfx.re/servers since October 2026. `sv_projectName`, `sv_projectDesc`, `tags` and `locale` in server.cfg no longer change the listing.

## Protection

All of these can break scripts that rely on the open behaviour. Turn on one, run the server, read the errors, go on.

| Setting | Effect |
|---|---|
| `set sv_entityLockdown relaxed` | clients cannot create script entities. `strict` blocks all client entities, `full` exists on Enhanced only |
| `setr sv_stateBagStrictMode true` | clients cannot write replicated state. Needs `setr`; with `set` the clients do not know and their writes vanish. Not together with pma-voice, whose client writes states |
| `set sv_filterRequestControl 2` | clients cannot take over entities that another player controls |
| `set sv_enableNetworkedSounds false` | players cannot play sounds for everyone |
| `set sv_enableNetworkedPhoneExplosions false` | default, leave it |
| `sv_scriptHookAllowed false` | default. Script Hook is what most menus need |

A new server on `none` has the first two on. ESX, QBCore, Qbox and ox_core write replicated state from the client in places, so created servers for them carry the lines as comments.

Per player the server allows 50 events a second with a burst of 200, more are dropped without a message, and far above it the player is kicked. `fivemforge server setting rateLimiter_netEvent_rate` shows a limit. Raise a limit only for a reason you measured: usually a loop sends too much.

## Legacy and Enhanced

`fivemforge check <server> --edition enhanced` reports what the other platform does not know.

- Enhanced only: `sv_devMode true` for client developer tools, at most 8 slots, never public. `sv_voiceChat`, `voice_internal` and `sv_mumble` belong to its own voice system: `fivemforge guide voice`.
- Enhanced takes one TCP and one UDP endpoint, runs the newest game build only, and stops the program on fatal errors.
- `sv_protectServerEntities`, `resource_advisories` and `svgui` exist on Legacy only.
- The pools that may grow differ. An Enhanced server with several add-on cars needs `increase_pool_size "MaxVehicleModelInfos" 1000` and the same for `MaxExtraVehicleModelInfos` (reported by several server owners).

## Lines to delete

`check` reports these as CFG-STALE with the replacement.

| Line | Now |
|---|---|
| `steam_webApiKey` | does nothing since November 2026. `sv_enforceSteamAuth true` when players must have Steam |
| `sv_endpointPrivacy` | player addresses are always hidden; the line only prints a warning |
| `onesync_enabled` | nothing: OneSync is on by default |
| `sv_lan 1` to run without a key | does not work |
| `ensure sessionmanager`, `ensure hardcap` | gone from the default resources; the server prints `Couldn't find resource` |
