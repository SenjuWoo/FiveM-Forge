---
title: Rules of the platform, the shop and the entry in the server list
summary: What the licence of September 2026 allows and forbids on a server, what may be sold, name and pictures in the server list, slots and plans
group: server
keywords: rules, terms, tos, pla, platform license agreement, tebex, monetization, sell, donation, vip, store, shop for real money, loot box, lootbox, gambling, copyrighted music, brand, server list, server entry, banner, tags, slots, 48 slots, allowed, legal, erlaubt, verkaufen, permitido
runs: yes
---
A summary in plain words of the [Creator Platform License Agreement](https://fivem.net/terms) of 10 September 2026, read on 2026-12-29. The page itself counts, and it changes.

## Forbidden

| What | In detail |
|---|---|
| money in, money out | players pay real money and somebody gets real money or its value back; gambling for real money |
| chance for sale | loot boxes, gacha, raffles: not for real money **and not for game money** |
| selling game money | for real money |
| selling things Rockstar made | cars, clothes and other items of the game itself |
| servers for a brand, adverts | an "official" server of a company; paid promotion inside the server |
| crypto | using, selling or advertising coins and tokens |
| a shop with other people's work | collecting resources of others and selling them to servers |
| music of others | songs that need a licence; the songs in the game may not be taken out or remixed either |
| the voices of the game | cutting or changing recorded lines |
| looking official | names or logos of Rockstar's games in the name or branding of the server |

Slot machines and card tables for game money are not named one by one; what is named is any chance that is *sold* for game money. Ask before a server is built around a casino.

## Required

- Website, shop and list entry name a working e-mail address of whoever runs the server.
- The same places say clearly: `<SERVER NAME> IS NOT APPROVED, SPONSORED, OR ENDORSED BY ROCKSTAR GAMES.`
- Whoever runs the server answers for what is on it, also for what players upload, and for the personal data in logs and tables: `fivemforge guide logging`.

## Sell something

[Tebex](https://docs.fivem.net/docs/server-manual/setting-up-a-tebex-store/) is the only payment provider allowed.

1. A person makes the account, proves who they are and connects the server. The secret goes into `secrets.cfg` as `sv_tebexSecret`, typed by that person.
2. Common: priority in the queue, more character slots, looks you made yourself.
3. A purchase runs a console command on the server. Only the console may use it, a second run does no harm, and it writes down what it gave:

```lua
-- server
RegisterCommand('givepriority', function(source, args)
    if source ~= 0 then return end                 -- 0 is the console: no player gets in here
    local license, days = args[1], tonumber(args[2])
    if not license or not days or days < 1 or days > 366 then return print('givepriority <license> <days>') end
    SetResourceKvpInt(('priority:%s'):format(license), os.time() + math.floor(days) * 86400)
    print(('priority for %s: %d days'):format(license, days))
end, true)
```

The law of your country holds too: refunds, taxes, age. A person settles that.

## The entry in the server list

Since 21 October 2026 it is written in the [portal](https://portal.cfx.re), not in `server.cfg`; without it the entry says "Missing server data".

| Field | Size |
|---|---|
| name, description, language | plain words: what players do here, not a list of scripts |
| tags | up to 5 |
| banner | 2560 x 280, at least 1825 x 200 |
| picture | 512 x 512, at least 256 x 256 |

## Slots

48 are free. More need a paid plan for the account that owns the key, and `sv_maxclients` set to that number: https://portal.cfx.re/subscriptions. OneSync carries up to 2,048. Start small: 20 players in 48 slots look full, 20 in 200 look empty.
