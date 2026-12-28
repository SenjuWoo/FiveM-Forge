---
title: A server with players: folders, ports, backups, updates
summary: What lies where, what a person must do by hand, daily backups that were tried, updating the server build with a way back, files for Linux
group: server
keywords: production, go live, host, vps, dedicated, root server, linux, systemd, backup, restore, update artifacts, roll back, rollback, firewall, ports, 30120, 3306, proxy, ddos, daily backup, keyvalue store
---
Work through it in this order. Every command takes `--dry-run`, which only says what would happen.

1. Four folders, apart from each other.
2. A person: key, firewall, ports, database user.
3. `fivemforge check <server>`, `surface <server>`, `server advisories <server>`; the rest of that list: `fivemforge guide server#before-it-goes-public`.
4. A backup, and one restore of it into a new folder as a test.
5. The same backup every day, copied to another machine.
6. Only then players.

- Always verify `server.cfg` convars before going public. For rented hosts that only give SFTP and a web panel, see `fivemforge guide existing-server#upload-to-a-rented-server-sftp-and-panel` (`fivemforge server push`); save the login once with `fivemforge server connect user@host --base /resources`, and for several developers use `fivemforge guide team-server` (`server sync --apply`).

## Keep four things apart

| What | Holds | Replaced by an update | In the backup |
|---|---|---|---|
| the server build | `FXServer.exe` or `run.sh` with `alpine/` | yes, as a whole | no, download it again |
| the server folder | `server.cfg`, `secrets.cfg`, `resources/` | no | yes |
| `txData` | admins, bans, settings of txAdmin | no | yes |
| the database | characters, money, vehicles | no | yes, as a dump |

txAdmin puts `txData` beside the build on Windows and into the build folder on Linux. `TXHOST_DATA_PATH` in its environment names another place: set it before the first start. When data lies inside the build folder, `server update` refuses; stop the server, move the data out, set that variable, start once, then update.

## What only a person can do

- **The licence key**: made at https://portal.cfx.re/servers/registration-keys and written into `secrets.cfg`, or typed into txAdmin. No agent asks for it.
- **The firewall** of the machine, and at home the router:

| Port | For | Open to the outside |
|---|---|---|
| 30120 TCP and UDP | the game; both, or nobody joins | yes |
| 40120 TCP | txAdmin | no; through a VPN or an SSH tunnel |
| 3306 TCP | MariaDB | no |

  Windows, in a PowerShell with administrator rights: `New-NetFirewallRule -DisplayName FiveM -Direction Inbound -LocalPort 30120 -Protocol TCP -Action Allow`, and once more with `UDP`. Linux with ufw: `ufw allow 30120`. A hoster often has a second firewall in its own panel.
- **The database user**: one for this server, with rights on its database only, never `root`. In MariaDB, with a long password of letters and digits: `CREATE USER ... IDENTIFIED BY ...`, then `GRANT ALL PRIVILEGES ON <database>.* TO ...`.
- **Joining** from outside of the network. No tool proves that the ports are open as well as one player does.

## Back up

```
fivemforge server backup <server> --out <folder on another disk> --keep 14
```

One zip with the server folder, the database and `txData`. It can run while people play: the database is dumped in one transaction, SQLite files go through SQLite. Before the zip counts, the dump is loaded into an empty database (with `fivemforge setup mariadb`) and every file is read back.

- The answer lists what is **not** in it under `not_saved`. On Legacy that is mostly `db/`, where `SetResourceKvp` writes: the server locks it while it runs, so a script that keeps data there needs one backup with the server stopped.
- `txData` elsewhere: `--txdata <folder>`.
- Tables that are not InnoDB are named. They can change during the dump; `ALTER TABLE <name> ENGINE = InnoDB` ends that.
- The zip holds `secrets.cfg` and the players. Treat it like the server itself, and never put it into a repository.

Every morning on Windows:

```
fivemforge server backup <server> --out <folder> --keep 14 --daily 05:00
```

It makes no backup now. It writes `backup.cmd` into that folder, with a log and a line for a second folder on another machine, and prints the `schtasks` command that a person runs once. On Linux the timer from `server linux` does it. A copy on the same disk is no backup.

## Restore

| You want | Command |
|---|---|
| to see whether the backup works | `fivemforge server restore <new folder> --from <zip>`: files, and a database of its own on a free port |
| the server back as it was | stop it, then `fivemforge server restore <server> --from <zip>` |
| the server without its database, or without `resources/` | add `--without database` or `--without resources`; what is left out stays as it is today |
| the restore undone | `fivemforge server restore <server> --undo` |

A restore into an existing server first saves what is there, database included. When a step fails, everything goes back by itself. Money that players earned after the backup is gone; tell them.

## Update the server build

```
fivemforge server backup <server>
fivemforge server update <folder of the build> --server <server> --dry-run
fivemforge server update <folder of the build> --server <server>
```

1. Read what changed: `fivemforge guide artifacts`. Announce it, stop the server; under txAdmin close txAdmin too, it is the same program.
2. `update` unpacks the new build beside the old one, checks it (the pinned checksum, for other builds on Windows the signature of Rockstar Games; on Linux nothing official exists), starts it without a key and lets it read your resources. Only then the folders change their names. `--to` takes a number, or an archive you downloaded.
3. Start, join, read the log: `fivemforge server logs --file <log>`.
4. Something is wrong: stop, `fivemforge server update <folder of the build> --undo`. The old build waits in `<folder>.old`; delete it after a few days.

A server that the forge starts itself has its build in `.fivemforge.json`; there `fivemforge server update <server>` is enough.

## Linux

`fivemforge server linux --out <folder>` writes three files for systemd: the server under txAdmin, a backup, its timer. The answer lists what a person does before that, in order. These files are written from the documentation and were not run by the forge.

- The server runs as a user of its own, not as root.
- File names count capital letters: `Client.lua` in the manifest and `client.lua` on the disk works on Windows only. `fivemforge check` reports it.
- Upload hidden files too: without `.fxap` a protected resource does not start.

## Behind a proxy

A proxy hides the address of the machine and takes attacks. The person sets it up at the provider; the server needs these lines: `sv_forceIndirectListing true`, `sv_listingHostOverride "<host name>"`, `sv_endpoints "<address of the proxy>:30120"`, `sv_proxyIPRanges "<address of the proxy>/32"`. With a wrong range all players share one address, and a ban or rate limit hits everybody. Close 30120 for all but the proxy, or the real address stays reachable.

## While it runs

- Restart once a day at an empty hour, by the schedule in txAdmin, and save on its event: `fivemforge guide txadmin#react-to-restarts-and-heals`.
- `fivemforge server logs --file <log>` explains the errors of the last start. Watch free disk space: logs and backups grow.
- Try changes on a copy: `server restore <new folder> --from <newest backup>` makes one, with its own database.
