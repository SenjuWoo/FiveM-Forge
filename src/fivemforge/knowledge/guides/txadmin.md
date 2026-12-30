---
runs: yes
title: txAdmin: panel, restarts, events, recipes
summary: Running a server under txAdmin, reacting to its restarts and heals in scripts, writing a recipe, and what cannot be automated
group: server
keywords: txadmin, panel, scheduled restart, recipe, txrecipe, deployer, deploy, ban, allowlist, whitelist, admin menu, txhost, 40120, restart warning
---
txAdmin comes with every server build. Started without `+exec`, the server program opens txAdmin on port 40120; with `+exec server.cfg` it runs that server directly. For development the second way is simpler (`fivemforge server start`); for a server with players txAdmin adds restarts, bans, a player list and a console in the browser.

First start with a server folder of the forge: a person opens `http://localhost:40120`, links their Cfx.re account, chooses "Existing Server Data" and names the folder and its `server.cfg`. The licence key stays in `secrets.cfg`.

- Keep port 40120 away from the internet, or behind a VPN. Whoever gets in owns the server.
- Do not start the same folder with the forge and with txAdmin at once. Both use the game port.
- `fivemforge server logs --file <txData>/<profile>/logs/fxserver.log` reads its log with the error table.
- There is no documented interface to restart resources or read the console from outside. Drive a server you develop on with `fivemforge server` and `fivemforge live`.

## Settings of the host

txAdmin 8 takes them from environment variables: `TXHOST_DATA_PATH` (where `txData` lives; set it on Linux, or a build update takes the folder along), `TXHOST_TXA_PORT`, `TXHOST_FXS_PORT`, `TXHOST_INTERFACE`, `TXHOST_MAX_SLOTS`, `TXHOST_API_TOKEN` for `GET /host/status`. `TXHOST_DEFAULT_CFXKEY` and `TXHOST_DEFAULT_DBHOST`, `DBPORT`, `DBUSER`, `DBPASS`, `DBNAME` fill in the setup page. Old launch options such as `+set txAdminPort` are deprecated.

`fivemforge server backup <server> --txdata <txData>` saves the admins, the settings and the player list (bans, warnings, allowlist) with the server. The allowlist is what txAdmin called whitelist before 8.1.0; older versions and many scripts still say whitelist.

## React to restarts and heals

A restart ends the program. Whatever a script holds only in memory is lost, so save on both events:

```lua
-- server
local function saveAll(reason)
    print(('saving because of %s'):format(reason))
    -- write everything that changed, in one transaction
end

AddEventHandler('txAdmin:events:scheduledRestart', function(data)
    if data.secondsRemaining == 60 then saveAll('scheduled restart') end
end)

AddEventHandler('txAdmin:events:serverShuttingDown', function()
    saveAll('shutdown')
end)

AddEventHandler('onResourceStop', function(name)
    if name == GetCurrentResourceName() then saveAll('resource stop') end
end)
```

Every event is `txAdmin:events:<name>` with one table. Used most:

| Event | Fields |
|---|---|
| `scheduledRestart` | `secondsRemaining`, `translatedMessage`; at 30, 15, 10, 5, 4, 3, 2 and 1 minutes |
| `serverShuttingDown` | `delay` in ms until the program ends, `author`, `message` |
| `playerHealed` | `target`, -1 for everybody. A medical script has to revive on it, or a downed player stays down |
| `announcement`, `playerDirectMessage`, `playerWarned`, `playerKicked`, `playerBanned` | to show them in your own design |

They are server events: never `RegisterNetEvent` them, or a client can send them. With your own display, switch the default off: `setr txAdmin-hideDefaultAnnouncement true`, and in the same way `hideDefaultDirectMessage`, `hideDefaultWarning`, `hideDefaultScheduledRestartWarning`.

## The menu in the game

`/tx` or `/txadmin`. The admin needs an account in txAdmin that is linked to the Cfx.re or Discord id they play with; `/txAdmin-reauth` signs in again. Rights are set per admin in the panel. They are not ACE rights: a framework command still asks for its own group (`fivemforge guide permissions`).

## Write a recipe

A recipe is one YAML file that builds a server folder in txAdmin's setup, under "Remote URL Template" or "Custom Template". It must leave `resources/` and `server.cfg` behind.

```
fivemforge txrecipe make <server folder, or none, ox, esx, qbcore, qbox> --out recipe.yaml
fivemforge txrecipe check recipe.yaml
fivemforge txrecipe run recipe.yaml --out <new folder>
```

`make` downloads code of others from its source at a fixed version, writes the cfg files and tables into the recipe, and leaves out what belongs to one machine: key, logins, addresses, admins. Resources of your own need a public repository that holds the server folder without `secrets.cfg`: `--repo <owner/name>@<commit>`. `run` does every step without the network, from the sources the forge has; `--use <owner/name>=<folder>` gives it another. What it lacks is listed under `missing`.

By hand it looks like this:

```yaml
$engine: 3
$onesync: on
name: My Base
version: 1.0.0
author: me
description: What it is
tasks:
  - action: download_github
    src: https://github.com/citizenfx/cfx-server-data
    ref: bb4991a608977650e59c647961dcf39d7ea98599
    subpath: resources
    dest: ./resources
  - action: write_file
    file: ./server.cfg
    data: |
      {{serverEndpoints}}
      sv_maxClients {{maxClients}}
      sv_licenseKey "{{svLicense}}"
      ensure mapmanager
      ensure spawnmanager
      ensure basic-gamemode
      {{addPrincipalsMaster}}
```

Actions: `download_github`, `download_file`, `unzip`, `move_path`, `copy_path`, `remove_path`, `ensure_dir`, `write_file`, `replace_string`, `connect_database`, `query_database`, `load_vars`, `waste_time`. Each takes `timeoutSeconds`.

- Name a commit as `ref`. A branch changes under your users, and without `ref` txAdmin asks GitHub for the main branch each time; more than 30 of those get turned away.
- Variables are written without spaces, `{{serverName}}`; a name txAdmin does not know stays in the file as text. They are filled in `server.cfg` at the end. For another file: `replace_string` with `mode: all_vars`.
- `server.cfg` needs `{{serverEndpoints}}`, or one address in both `endpoint_add_tcp` and `endpoint_add_udp`. `set onesync` does not belong there: `$onesync: on` stands at the top.
- `connect_database` stands before the first `query_database`. With a database the cfg needs `set mysql_connection_string "{{dbConnectionString}}"`.
- `copy_path` keeps files that are already there unless `overwrite: true`; `move_path` fails when the target exists.
- In `replace_string`, `search` is a regular expression, also with `mode: literal`: write `\.` and `\[`.
- The database txAdmin creates is `utf8` with 3 bytes. Tables that hold names or chat say `DEFAULT CHARSET=utf8mb4` themselves.
- The password goes into the connection string as it is. Letters and digits only.
- Leave out `hardcap`, `sessionmanager` and `[gameplay]/chat`; they are no longer in the default resources.

Then `fivemforge check` and `fivemforge server scan` on the folder that `run --out` wrote. `check` says that the database login stands in `server.cfg`: txAdmin puts it there, and a person can move it to `secrets.cfg` afterwards. The run inside txAdmin needs a key and a person.
