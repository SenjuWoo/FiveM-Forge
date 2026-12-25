---
title: Joining: from Connect to the loading screen
summary: Whitelist, bans and queue, what a deferral may and may not do, identifiers since 2026, moving characters after a changed licence, who else holds the player at the door
group: server
keywords: playerConnecting, deferrals, defer, presentCard, adaptive card, whitelist, allowlist, ban, queue, priority queue, reserved slots, identifiers, license, license2, fivem, xbl, live, steam, discord, licence changed, lost characters, playerJoining, playerDropped, player tokens, setKickReason, connecting, handover
runs: yes
---
| You want | Do |
|---|---|
| whitelist, bans, queue, rules card, all in one place | `fivemforge new connection <name>` |
| one extra check in a resource of yours | `fivemforge recipe connect-gate` |
| admin rights by Discord role | `fivemforge recipe discord-roles`; whitelist by role: `fivemforge new connection <name> --set access=discord` |
| only a whitelist or bans, without a script | txAdmin has both: `fivemforge guide txadmin` |
| to know what happens after the loading screen | `fivemforge guide characters` |

## The order

| Moment | Side | What holds |
|---|---|---|
| `playerConnecting(name, setKickReason, deferrals)` | server | `source` is a **temporary** id of 65536 or more. Identifiers and name are there, a ped is not |
| download of resources, loading screen | client | can take minutes on the first visit; the slot is taken |
| `playerJoining(oldId)` | server | `source` is the final id. What you kept under the temporary one moves now: `oldId` is that number as text |
| `NetworkIsSessionStarted()` is true | client | scripts may ask the server for data |
| character, look, spawn | both | `fivemforge guide characters` |
| `playerDropped(reason, resourceName, clientDropReason)` | server | `source` is valid until your first `Wait`: read what you need, then save |

Somebody who gives up while a deferral is open vanishes without any event, also without `playerDropped`. `GetPlayerName(src)` answers nil then: a queue has to ask from time to time.

## A deferral that holds

```lua
-- server
AddEventHandler('playerConnecting', function(_, _, deferrals)
    local src = source -- before the first Wait
    deferrals.defer()
    Wait(0)

    local licence = GetPlayerIdentifierByType(src, 'license2') or GetPlayerIdentifierByType(src, 'license')
    if not licence then return deferrals.done('No Rockstar licence reached this server. Restart FiveM and try again.') end

    deferrals.update('Looking you up ...')
    -- ask the database here, with pcall and an answer for the case that it fails
    deferrals.done()
end)
```

- `done()` lets in, `done('text')` refuses. **`done(nil)` refuses too**, with "Unknown error". So never `return deferrals.done(reason)` with a reason that can be nil.
- A forgotten `done` holds the player for good: the server does not time out. Every path ends in `done`, also the one after an error.
- `defer()` counts per resource. The server waits for all of them, and the first refusal wins. Players read `<resource>: <text>`.
- There is one place for a card. A second card, also one of another resource, replaces the first. What comes back from `presentCard` is typed by a stranger: check it.
- `CancelEvent()` with `setKickReason('text')` works only without a deferral and before the first `Wait`.
- When the database is down, somebody has to decide: let everybody in, or nobody. Bans that cannot be read are the reason to choose nobody but staff.
- JavaScript on Enhanced: keep the object (`kept.push(deferrals)`), or the garbage collector can end the deferral of another resource. .NET: call `done` with an empty argument list.

## Who else stands at the door

| Server | Already holds connecting players |
|---|---|
| ESX | `es_extended`, `esx_identity`, `esx_multicharacter`; `esx_whitelist` when it is switched on |
| QBCore | `qb-core`: closed server, whitelist by ACE, ban table, second client with the same licence |
| Qbox | `qbx_core`: the same, and a **queue that is on by default**. Off: `set qbx:enablequeue "false"` above `ensure qbx_core` |
| ox_core | `ox_core`: loads the user, checks bans |
| old server folders | `hardcap` refuses at a full server, before any queue. It is no longer part of cfx-server-data |

One queue and one whitelist per server: two that do not know each other count slots twice. `fivemforge check <server>` finds that as `CONNECT-TWICE`.

## Identifiers

| | Since 2026 |
|---|---|
| `license2:`, `license:` | the value **changes for some players**, in steps since 24 June 2026 |
| `fivem:` | the Cfx.re account. Stays when the licence changes; missing when the player is not signed in |
| `discord:` | only when Discord runs and is allowed; people can share or change it |
| `steam:` | only when the player has linked Steam to their Cfx.re account; `steam_webApiKey` does nothing any more |
| `xbl:`, `live:` | gone since 27 April 2026. Delete checks that ask for them |
| `ip:` | not a person, and private: do not store it |

What follows for a script that keeps data about people:

1. An account has a number of its own. Identifiers are rows that point to it, every one the person ever showed.
2. `license2`, `license` and `fivem` may find an account. `discord` and `steam` may only find a **ban**, or two people who share a Discord become one.
3. No identifier wanders to another account by itself. Staff joins two accounts by a command.
4. Player tokens (`GetNumPlayerTokens`, `GetPlayerToken`) are for bans only.

The `connection` template does all four; `getAccount(source)` gives other scripts the number.

## Lost characters

"All my characters are gone", from one player and not from everybody, mostly means a changed licence. The rows are still there.

1. Until 24 June 2027 the player can choose another linked identity in the settings of the FiveM client and restart it. That is the clean way.
2. Else staff moves the rows. Make a backup, have the player offline, and compare: the person must own both identifiers. Name and Discord prove little.

| Framework | What finds the characters | Move |
|---|---|---|
| QBCore, Qbox | `players.license`, with its prefix | `UPDATE players SET license = '<new>' WHERE license = '<old>'` |
| ox_core | `characters.userId`, from `users.license2` | the new licence has got a new row in `users`: `UPDATE characters SET userId = <new> WHERE userId = <old>` |
| ESX | `users.identifier`: `char1:` and the licence **without** its prefix | the same text is in the tables of many other scripts too, as `owner` or `identifier`. Change all of them in one transaction, or cars and houses stay behind |
| own table by licence | your column | add a column for `fivem:` now, before it happens |

The tables of an ESX server that hold it: `SELECT table_name, column_name FROM information_schema.columns WHERE table_schema = DATABASE() AND column_name IN ('identifier', 'owner')`.

## Why somebody left

The third value of `playerDropped` tells more than the text: 1 a resource kicked, 2 the client left, 3 the server ended it, 4 the same person came in again, 5 timed out, 6 timed out with commands waiting, 7 the server shuts down, 8 and more a rate limit. After 5 and 6, somebody is likely to come right back: a queue keeps their place.

## When it goes wrong

| Seen | Cause |
|---|---|
| "Unknown error" at the door | `deferrals.done(nil)` |
| stuck on one text for ever | a path without `done`, or an error behind `defer()`: read the server console |
| the card flashes and is gone | two resources show cards |
| data of a player is missing after the loading screen | kept under the temporary id: move it in `playerJoining` |
| behind nginx the attempt ends at once | the proxy needs `proxy_http_version 1.1` |
| everybody is refused since April 2026 | a check still asks for `xbl:` or `live:` |

Try it offline: `sim:connect` in a spec presses Connect, `p:connection()` shows what the player reads, `p:submit` answers a card, `p:drop` gives up. `fivemforge guide test-api`.
