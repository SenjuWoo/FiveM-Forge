---
title: Making, starting and publishing a server
summary: From an empty folder to a server people can join: create, scan, licence key, start, logs, and what changes before it goes public
group: server
keywords: server, fxserver, create, start, stop, logs, console, licence key, license, public, localhost, port, folder, new server, hosting
---
```
fivemforge setup fxserver libs qbox
fivemforge server create myserver --framework qbox
fivemforge check myserver
fivemforge server scan myserver
fivemforge boot myserver --framework qbox --players 2
```

Up to here no licence key and no game is needed. `check` reads files, `server scan` lets the real server program read every manifest and server.cfg, `boot` runs the scripts in the simulator with players. Together they find most of what would go wrong on a first start.

`--framework` takes `none`, `ox`, `esx`, `qbcore` or `qbox`. `--edition enhanced` makes a server for FiveM for GTA V Enhanced; without it the server is for Legacy.

## The licence key

Nobody can join a server without one, also not on a home network: `sv_lan 1` does not change that. Without a key the program only runs a single server script (`fivemforge guide proof`).

1. A person signs in at https://portal.cfx.re/servers/registration-keys and creates a key. It is free, up to 3 per account.
2. The person writes it into `secrets.cfg` of the server: `sv_licenseKey "cfxk_..."`.

An agent never asks for the key, never types it and never prints it. `secrets.cfg` is ignored by Git; keys found in public repositories get reported and must be renewed. If a key was shown anywhere, renew it in the portal.

## Start and drive it

| Command | Does |
|---|---|
| `fivemforge server start myserver` | starts in the background, answers when players can join or with the reason why not |
| `fivemforge server status` | phase, players, problems since the start |
| `fivemforge server run ensure shop` | any console command, with what the server printed after it |
| `fivemforge server logs --tail 50` | the log; `--grep shop` filters, `--file <log>` reads one from txAdmin or a hoster |
| `fivemforge server restart`, `server stop` | ends only the program the forge started |
| `fivemforge server devcopy <src> --out <dest> [--link-streams]` | a copy that only listens on this PC, with `forge-live`; `.fxap` packs are left out. It writes only into a folder it made itself, never changes the source, and leaves keys, passwords and identifiers of real people out of `server.cfg` (config files inside resources are copied as they are). `--force` renews it: files you added stay, files you changed move to `.forge-devcopy-aside` |
| `fivemforge server deploy-plan [repo] --since <ref> [--out <stage>]` | what changed since `<ref>`: files, `restart_commands`, whether players must reconnect. `server_owned` patterns of `.fivemforge.json` are held back |

The server of the folder you are in is used, otherwise the one started last. `--server <folder>` names another.

`start` uses the endpoints of server.cfg, and `listens_on` in the answer says who can reach it. While they say 127.0.0.1 it starts at once. With any other address other computers can join, so it starts only with `--public`: a decision of the person, not of an agent. Windows may then ask about its firewall. `server scan` and `real` listen on this PC only, whatever server.cfg says.

After a change to a resource: `fivemforge server run refresh`, then `fivemforge server run ensure <name>`. Without `refresh` the server keeps the old manifest. With a player connected, `fivemforge live restart <name>` does both and also reads the errors of the client.

Join from the same PC: F8 in the FiveM menu, `connect 127.0.0.1`. Another port: `connect 127.0.0.1:30121`.

## Before it goes public

The created server listens on this PC only, has 8 slots and is not listed. Work through this in order:

1. `fivemforge live remove <server>`. Delete `qb-devlogin` and other development resources; a QBCore server needs a character resource in its place.
2. Enhanced: remove `sv_devMode true`. It gives everyone developer tools.
3. `endpoint_add_tcp "0.0.0.0:30120"` and the same for udp. Open that port for TCP and UDP in the firewall of the machine and, at home, in the router. From here on `server start` needs `--public`.
4. `sv_maxClients`: up to 48 is free. More needs a plan, and so does streaming custom clothing above 10 slots: https://fivem.net/server-hosting.
5. Remove `sv_master1 ""` to appear in the server list. Name, tags, banner and icon come from https://portal.cfx.re/servers, not from server.cfg.
6. A database user of its own with rights on one database, not `root`. The database port stays closed to the outside.
7. An rcon password only if something needs rcon. A console or txAdmin does not.
8. `fivemforge check <server>`, `fivemforge server advisories <server>` and `fivemforge surface <server>` for what clients can reach.
9. Back up database, `secrets.cfg` and resources once a day to another machine, and restore one backup as a test.

Protection settings to try before opening, one at a time, with the scripts of the server running: `fivemforge guide server-cfg#protection`.

## Foreign resources in the folder

`.fivemforge.json` lists folders with code of others under `third_party`. `check` counts what it finds there and does not list it, so your own findings stay readable. Security advisories and syntax errors always show. `fivemforge check <folder of that resource>` shows everything, `fivemforge audit <folder>` looks for backdoors.

An existing server, made by hand or by txAdmin: `fivemforge survey <folder>`, then the same commands. Nothing in it has to be converted.

## Linux and hosting

The same folder works on Linux: `bash <server build>/run.sh +exec server.cfg`, started inside the server folder. Two things break there and not on Windows: file names differ by capital letters, and hidden files such as `.fxap` get lost in uploads.

Keep four things apart, so an update replaces only the first: the server build, the server folder, `txData`, the database. Run it as a user without administrator rights. Updating: `fivemforge guide artifacts`. Web panel, restarts, admins: `fivemforge guide txadmin`.

## Shared live server (more than one developer or agent)

Before editing a server other people use, run the awareness pass: `fivemforge server sync --all --dry-run` and read `awareness` (git dirty files and recent commits, `live` tag vs `HEAD`, server running state, panel activity since the cursor, untracked ignored/binary packs), plus `prerequisites` and `coverage`. Read `STATE.md`/`PLAN.md`/owner notes first; live database or editor values override config files and some editors write files at runtime. Use whichever available route is best for the job (panel key, saved SFTP, direct address, or `--test`); on a shared server inspect/sync the live server first and ask before overwriting or assuming — your local copy is not automatically authoritative. Never overwrite concurrent edits; ask before upload, restart, console or database changes; after work report what ran, what was simulated and what is local vs live. Multi-file pushes return one `manifest` (root, paths, sizes, sha256) and one summary: `fivemforge server push`/`server mailbox push` already do; a panel `files/write` loop should build one manifest, verify every file against it, and report one summary instead of one manifest per file. Full protocol: `fivemforge guide team-server#live-shared-server-awareness-pass-do-this-before-editing` and `#one-manifest-for-a-multi-file-push`.
