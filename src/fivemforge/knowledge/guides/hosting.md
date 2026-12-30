---
title: Where to run a server
summary: Own PC, game host, virtual or root server: what each can and cannot do, how much it needs, who holds the accounts, and moving house
group: server
keywords: hosting, rent a server, vps, root server, dedicated server, game host, own pc, home server, how much ram, which cpu, cost of a server, ddos, move server, change host, umziehen, mieten, alquilar
---
Build and try on your own PC (`fivemforge guide server`), rent a machine when others play. For a first public server a host with a FiveM panel is the shortest way. A root server gives more power for the money and needs somebody who looks after it.

| | Good for | Cannot |
|---|---|---|
| own PC | building, tests with friends | run while the PC is off; carry strangers: they learn your address, and one attack takes your line down |
| game host with a panel | the first public server | often no other programs beside it. Ask before: SFTP, the database from outside, a free choice of the server build |
| virtual server (VPS) | small servers with somebody who knows Linux | steady speed: others share the processor |
| root server | many players, several servers | look after itself: updates, firewall and backups are yours |

## What it needs

- **The speed of one core** counts, not the number of cores: the scripts of all resources share one thread. Ask for the exact processor, not for "8 vCores".
- **Memory**: 8 GB for a small server, 16 GB with a database beside it.
- **Disk**: SSD, three times the size of `resources` with the backups.
- **Line**: every new player downloads all your packs once. 5 GB for 100 new players is 500 GB.
- **Place**: near the players.
- **Protection against attacks** that knows FiveM: UDP on 30120. A protection for websites does not help.

The sizes are experience, not measured here. Measure yours: `fivemforge optimize <server>` before, `resmon` in F8 and the server console while people play.

## Who holds what

Write it on one page, for **two** people: the account at the host, the key at portal.cfx.re, the domain, Discord, the shop, the bot. A server where one person holds all of it dies with the first quarrel. A key belongs to the account that made it: a new owner makes a new one.

## Move to another machine

1. The new machine gets the same server build and an empty database of the same kind.
2. Tell the players when. Stop the server, so that nobody plays into the old database.
3. `fivemforge server backup <server> --out <folder>`; copy the zip over.
4. There: `fivemforge server restore <folder> --from <zip>`. It loads the database as well.
5. New: the address in Discord, `endpoint_add_*` when it names an address, the firewall, the database password.
6. Start, join, look at one character with a car and a house. Keep the old machine for two weeks.

Firewall, users and updates of the server program: `fivemforge guide production`.
