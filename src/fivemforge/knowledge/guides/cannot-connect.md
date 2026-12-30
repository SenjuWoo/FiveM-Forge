---
title: Nobody, or somebody, cannot join
summary: Find out in one minute whether it is the server, the way to it or one player's PC, then the steps for each, and what throws players out while they play
group: server
keywords: cannot connect, can't join, cannot join, connection timed out, could not connect, friends cannot join, server not visible, not in the server list, server browser, private server, port forwarding, port 30120, info.json, awaiting scripts, stuck loading, fetching info, failed to get info, disconnected, timeout, kicked out, verbindung, conectar
---
Open `http://<address>:30120/info.json` in a browser, from outside your own network (a phone without WLAN).

| What happens | Then |
|---|---|
| no page | the server or its port: next section |
| a page, but nobody gets in | UDP on 30120 is closed: the page only needs TCP, the game needs both |
| a page, and only one person cannot | his PC: "One player" |
| all get in and are thrown out later | "Thrown out while playing" |

An exact message: `fivemforge explain "<the message>"`.

## Nobody gets in

1. Does it run? `fivemforge server status` for a server the forge started, else its console: no line about the licence key may stand there. Without a key nobody joins, not even at home.
2. On the same PC: press F8 in FiveM, type `connect 127.0.0.1:30120`. This works and the outside does not: it is the network.
3. The firewall of the machine, and the one in the panel of the host: 30120 for TCP **and** UDP. The lines for Windows and Linux: `fivemforge guide production#what-only-a-person-can-do`.
4. `server.cfg` has `endpoint_add_tcp "0.0.0.0:30120"` and the same with `udp`. With an address instead of `0.0.0.0` it listens on that one only.
5. A server program more than three months out of support cannot be joined from the list: `fivemforge guide artifacts`.
6. The script at the door: a deferral that never ends holds everybody. Leave it out for one test, then `fivemforge guide joining`.

## Only people outside my house cannot

The router does not pass visitors on. Forward port 30120, TCP and UDP, to the PC with the server. They connect to your public address, not to `192.168...` or `10...`. Some providers give no public address (the router shows one from `100.64` to `100.127`): then forwarding cannot work, and a rented server is the way.

Joining your own server by the public address often fails from inside. That is the router, not the server: use `127.0.0.1`.

## It is not in the list

- Up to 8 minutes pass before a new server appears.
- `sv_master1 ""` in `server.cfg` makes it private: delete the line.
- "Missing server data": name, tags and banner are set in the portal since October 2026: `fivemforge guide rules-and-listing`.
- A router that changes the outgoing UDP port keeps a server out of the list although joining by address works.

## One player

Try to join after each:

1. Does another server work? No: it is his FiveM. Yes: this server, or its files on his PC.
2. Restart FiveM, without VPN and without programs that change graphics or draw over the game.
3. Damaged download: close FiveM, delete `server-cache-priv` in `%localappdata%\FiveM\FiveM.app\data`. It is downloaded again.
4. "Error loading component": delete `caches.xml` in the FiveM application data.
5. The splash screen turns for ever: delete `%appdata%\citizenfx\ros_id.dat` and `%localappdata%\DigitalEntitlements`, then sign in again.
6. His antivirus holds files back: allow the FiveM folder.
7. The door of the server: whitelist, ban, slots. The server console names it.

## Stuck while loading

| Where | Usually |
|---|---|
| "Downloading" for a long time | many or big files: `fivemforge optimize <server>` |
| "Awaiting scripts" | a client script waits for something that never comes: the first red line in F8 |
| the loading screen stays | the script that ends it has an error: `fivemforge guide loading-screen` |
| falls through the world | the player is placed before the map is there: `fivemforge guide characters` |

## Thrown out while playing

- **One player**: his game froze or crashed, or his line dropped. `Server->client connection timed out` is how the server says it, not the cause.
- **Several in the same second**: the server stood still. Look above it in the console for `server thread hitch warning`, then `fivemforge optimize <server>`.
- **Several at the same place**: a map file crashes the game there: `fivemforge guide debugging#the-game-crashes`.
- **`Reliable network event overflow`**: a script sends too much: `fivemforge guide events`.

Sources: docs.fivem.net, pages Server Issues, Client Issues and End of support; messages from the source of the client. Read 2026-12-29.
