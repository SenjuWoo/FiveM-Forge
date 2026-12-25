---
title: Logs: what to write down, and where
summary: Console, Discord, database or a log service: which for what, what belongs into a line, privacy, how long to keep it, and finding a cheater in it later
runs: yes
group: server
keywords: log, logs, logger, logging, audit, audit log, staff log, money log, history, lib.logger, loki, grafana, datadog, fivemanage, who did it, refund, proof, retention, privacy, gdpr, print
---
| Place | Good for | Bad for | Start |
|---|---|---|---|
| server console | start, errors, a wrong config | anything you look up later | `print`, and `fivemforge server logs` |
| Discord | staff who want to see it happen | proof, searching, large amounts | `recipe discord-log` |
| database | money, items, staff actions: who, what, how much, weeks later | thousands of lines a minute | `recipe logger-database` |
| log service (Loki, Datadog, Fivemanage) | large servers, search and graphs over all scripts | proof: a batch is lost when the service refuses it | `lib.logger` of ox_lib |

Most servers want two: the database for what counts, Discord for what staff should notice. Both recipes fit into the same resource.

## What to write down

- Everything that creates, moves or removes money and items: event, person, target, amount, where it came from.
- Every staff command, with the person it was used on.
- Every refused request that a normal client cannot send: a negative amount, an unknown shop, a place far away. Ten of them from one person are a cheater.
- Not: each click, positions every second, chat. Nobody reads it, and it hides the line that matters.

One line answers who, what, on whom, how much and why. Use a short fixed name for the event, because you search by it: `sale`, not `Bob sold a car`.

```lua
-- server
RegisterNetEvent('depot:claim', function(amount)
    local src = source
    if math.type(amount) ~= 'integer' or amount < 1 or amount > 100 then
        return print(('depot | refused | %s [%d] | amount %s'):format(GetPlayerName(src), src, tostring(amount):sub(1, 40)))
    end
    print(('depot | claim | %s [%d] | %d'):format(GetPlayerName(src), src, amount))
end)
```

## Rules

- Log on the server, after the action succeeded, or name it as refused. A log sent by a client proves nothing, and an event that lets clients write logs is a way to fill your Discord.
- The person is the character id and the licence. A server id means nothing tomorrow, and a name can be changed.
- Texts from players lose colour codes, line breaks and mentions before they are written; both recipes do it. Otherwise a name writes a second line into your console.
- No tokens, no passwords, no `ip:`. ox_lib removes the ip by itself.
- Sending must never hold up the game: collect, send in batches, put a limit on what waits.
- Money and its record in one step where they must not differ: both statements in one `MySQL.transaction`. See `fivemforge guide database`.

## Keep it for a while, not for ever

Licences and names are personal data. Say in your rules what you store and for how long, delete old rows by themselves, and be able to delete those of one person. `logger-database` deletes rows older than the convar `<resource>:audit_days`, 90 at the start.

```sql
SELECT happened_at, action, target, amount FROM myscript_audit WHERE who = 'license2:...' ORDER BY id DESC LIMIT 50;
SELECT who, COUNT(*) AS times, SUM(amount) AS total FROM myscript_audit WHERE action = 'sale' AND happened_at > NOW() - INTERVAL 1 DAY GROUP BY who ORDER BY total DESC LIMIT 20;
```

The second one finds an exploit: the person at the top earned ten times as much as the next.

## A log service with ox_lib

```
set ox:logger "loki"
set loki:endpoint "<address>"
set loki:user "<user>"
set loki:password "<password>"
```

`datadog` reads `datadog:key` and `datadog:site`, `fivemanage` reads `fivemanage:key` and `fivemanage:dataset`. The keys belong into `secrets.cfg`, by the hand of the person who owns them.

```lua
-- server
AddEventHandler('depot:claimed', function(src, amount)
    lib.logger(src, 'depotClaim', ('took %d'):format(amount), 'amount:' .. amount)
end)
```

It waits 500 ms, sends all lines of that time at once and adds the identifiers of the player without the ip. When the service answers with an error, the batch is gone.

## Reading what is there

- `fivemforge server logs --server <folder> --grep <text>`, or `--file` for a log from txAdmin or a host.
- `fivemforge explain "<line>"` for an error in it.
- txAdmin writes its own logs into `<txData>/<profile>/logs/`.
