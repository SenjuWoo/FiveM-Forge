---
title: vRP servers
summary: The two vRP families, what each function is called, the proxy, the traps
group: frameworks
keywords: vrp, vrpex, creative network, creative, dunko, passport, getUserId, tryPayment, PaymentBank, TakeItem, GenerateItem, proxy, tunnel, getInterface, vRP.Prepare, brazil, base creative, user_id
---
Many of the largest servers run vRP, most of them Brazilian. It is a framework to work with, not one to start with: the original has been asleep since 2025, and every base renamed functions. For a new server take Qbox (`fivemforge server create <name> --framework qbox`, `setr ox:locale pt-br`).

`fivemforge survey <server>` names the family and how its proxy answers. Then read the `vrp` folder of that server: a function counts when it stands there, not when a forum names it.

## Two families

| | Classic: vRP 1, vRPex, dunko | Creative Network and its forks |
|---|---|---|
| Sign in the code | `vRP.getUserId` | `vRP.Passport` |
| Player id | `getUserId(src)`, nil if unknown | `Passport(src)`, **false** if unknown |
| Back to the player | `getUserSource(user_id)` | `Source(Passport)` |
| Cash | `getMoney`, `giveMoney`, `tryPayment` | an **item**: `dollars`, in some forks `dollar` |
| Bank | `getBankMoney`, `giveBankMoney`, `setBankMoney` | `Identity(Passport).Bank`, `GiveBank`, `PaymentBank` |
| Cash and bank together | `tryFullPayment` | `PaymentFull` |
| Items | `getInventoryItemAmount`, `giveInventoryItem`, `tryGetInventoryItem` | `ItemAmount`, `GenerateItem`, `TakeItem`, `CheckWeight` |
| Job | `getUserGroupByType(user_id, 'job')`, `""` for none | `GetUserType(Passport, 'Work')`, `HasGroup(Passport, name, level)` |
| Rank | none, every rank is a group | `GetUserHierarchy(Passport, name)`, **1 is the highest** |
| Duty | none | `HasService(Passport, name)` |
| Arrives | `vRP:playerSpawn (user_id, src, first)`, again after every death | `Connect (Passport, src, first)` or `CharacterChosen` |
| Leaves | `vRP:playerLeave (user_id, src)` | `Disconnect (Passport, src)` |
| Job changes | `vRP:playerJoinGroup`, `vRP:playerLeaveGroup (user_id, group, type)` | no event |
| SQL | statements named `vRP/name` | `vRP.Prepare(name, sql)`, `vRP.Query(name, params)` |

## How a call travels

Other resources reach vRP through an event, the proxy. There are two kinds, and the wrong one looks like "the function returns nil":

| | Old proxy | New proxy |
|---|---|---|
| In your script | `vRP.getUserId({ src })`, all arguments in one table | `vRP.getUserId(src)` |
| The answer | goes to a callback | comes back as the event `vRP:<resource>:proxy_res` |
| Sign in `vrp/lib/Proxy.lua` | no `:proxy_res` | `:proxy_res`, with the colon |

`proxy_res` without the colon also finds the function `proxy_resolve` of the old file.

## A script for vRP

`fivemforge new bridge <name> --set vrp=yes` adds an adapter to the bridge that covers ESX, QBCore, Qbox, ox_core and ND_Core. It finds out the family and the proxy by itself. Your scripts then call `Bridge.removeMoney(src, 'cash', 50, 'coffee')` as on every framework.

What it cannot give you there:

| Function | On vRP |
|---|---|
| `Bridge.getName` | the name of the player; each fork keeps the name of the character under other fields of `getUserIdentity` or `Identity` |
| `Bridge.getJob().label` | the name of the group |
| `Bridge.getJob().grade` | classic 0; creative the level, where 1 is the boss. `grade >= 3` means the opposite there |
| `Bridge.setJob` | classic only; creative answers false |
| `Bridge.setDuty`, `onUse`, licences, owned vehicles | nothing: each fork has its own way |

If cash is called differently: `set <name>:vrp_cash "dollar"` in `server.cfg`, with `_` instead of `-` in the name.

## Traps

- **The give functions answer nothing.** Read the amount before and after when it matters.
- **`TakeItem` takes from one slot and wants the exact name.** `ItemAmount` counts by the base name: a worn `knife-170000-7` counts as `knife` and cannot be taken as `knife`.
- **Check amounts yourself.** `tryFullPayment` of dunko accepts negative amounts in part, and a negative payment is a gift.
- **`GetBank` wants the player in one fork and the passport in another.** `Identity(Passport).Bank` is the same in both.
- **`false` is not `nil`.** `if vRP.Passport(src) == nil` never finds a missing player.
- **`vRP:playerSpawn` fires after every death.** Load your data only when `first` is true, or when you do not know the character yet.
- **Leaked bases can carry backdoors.** `fivemforge audit <server>` before you start one.

## Check it

`fivemforge test <name>` runs the adapter behind a small vRP of both families and both proxies. A real base differs in details: try money, items and the job once on a copy of that server, and report what you could not try.
