---
title: Making, starting and publishing a server
summary: From an empty folder to a server people can join: create, scan, licence key, start, logs, and what changes before it goes public
group: server
keywords: server, fxserver, create, start, stop, logs, console, licence key, license, public, localhost, port, folder, new server, hosting
---
```
fivemforge setup fxserver libs mariadb qbox
fivemforge server create myserver --framework qbox --ready
```

Half a minute later everything is there but the licence key: the folder, a database with its tables, a job and a map to begin with, git with the first version, the project file, and every test below has passed. The answer lists each step. `--resource shop:myshop` makes that instead of the job and the map, and may stand there several times; `fivemforge new` lists the templates. Without `--ready` it makes only the folder, and these lines do the rest:

```
fivemforge check myserver
fivemforge server scan myserver
fivemforge boot myserver --framework qbox --players 2
```

None of this needs a licence key or the game. `check` reads files, `server scan` lets the real server program read every manifest and server.cfg, `boot` runs the scripts in the simulator with players. Together they find most of what would go wrong on a first start.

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
| `fivemforge server logs --since 10m` | what went wrong in the last ten minutes: which resource how often, with the line of code |
| `fivemforge server logs --tail 50` | the log; `--grep shop` filters, `--file <log>` reads one from txAdmin or a hoster |
| `fivemforge server restart`, `server stop` | ends only the program the forge started |
| `fivemforge server devcopy <src> --out <dest> [--link-streams]` | a copy that only listens on this PC, with `forge-live`; `.fxap` packs are left out. It writes only into a folder it made itself, never changes the source, and leaves keys, passwords and identifiers of real people out of `server.cfg` (config files inside resources are copied as they are). `--force` renews it: files you added stay, files you changed move to `.forge-devcopy-aside` |
| `fivemforge host plan` | a server at a host: what is committed and not uploaded yet, and whether the server has to stop for it |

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

## A server other people work on

`fivemforge host sync --all` shows what they changed since the last upload, before you change something and before you upload: `fivemforge guide team`. A server at a host: `fivemforge guide hosted-server`.
