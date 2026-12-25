# {{title}}

The core of the server: who is connected, which character they play, what they own. Jobs, shops and garages are resources of their own and use the public API below. `{{name}}_miner` shows how.

## server.cfg

```cfg
setr sv_stateBagStrictMode true
set mysql_connection_string "mysql://user:password@localhost/{{ident}}?charset=utf8mb4"

# the core gives characters the principals group.<job> and group.<job>:<grade>
add_ace resource.{{name}} command.add_principal allow
add_ace resource.{{name}} command.remove_principal allow

# staff: may use /setgroup, /addmoney, /linkuser and /logout
add_ace group.admin command allow
add_principal identifier.license:<yours> group.admin

ensure oxmysql
ensure ox_lib
ensure {{name}}
ensure {{name}}_miner
```

The core spawns players itself and turns the automatic spawn of `spawnmanager` off; remove other resources that spawn players. The tables are created at the first start. For a change of the tables: `fivemforge migrate new <this folder> <what>`; never edit a migration that has run, the core refuses to start with it.

## Accounts of players

Characters belong to an account of the core. The table `{{ident}}_identifiers` lists what leads to it: `license2`, `license` and `fivem`. Since June 2026 the licence of some players changes. Who is signed in with the same Cfx.re account is still found. For everybody else staff use `/linkuser <player> <old identifier>`; the player list of txAdmin shows the old identifier. Discord and Steam never open an account, because they can be shared.

## With ox_inventory

1. `fivemforge server add <server> ox_inventory` puts the folder `ox_inventory` from here into `ox_inventory/modules/bridge/{{name}}`. By hand: copy it there. Do it again after each update of ox_inventory.
2. Add `setr inventory:framework "{{name}}"` to server.cfg.
3. `ensure ox_inventory` after `{{name}}`.

The account `cash` is then the item `money`. All functions below work the same. Cash that arrives while a character is away waits in the account and goes to the inventory at the next login. Food and drink from ox_inventory's `data/items.lua` change the statuses.

## Using it from another resource

```lua
-- fxmanifest.lua
shared_scripts { '@ox_lib/init.lua', '@{{name}}/lib/init.lua' }
dependency '{{name}}'
```

```lua
-- server
Core.onLoaded(function(src, charId) print(Core.getCharacter(src).name) end)

if Core.removeMoney(src, 'cash', 50, 'bread') then giveBread(src) end

local ok, reason = Core.transfer({ player = src, account = 'bank' }, { group = 'police' }, 300, 'fine')
```

A refusal returns `false` and one of: `not_loaded`, `invalid_amount`, `insufficient_balance`, `unknown_account`, `duplicate_request`, `no_space`, `refused`, `error`. A wrong kind of argument raises an error with the name of the calling resource.

| Server | |
|---|---|
| `getCharacter(src)` | name, groups, accounts, statuses, public metadata, `charId`; `nil` while the player chooses |
| `getCharId(src)`, `getPlayer(charId)`, `getPlayers()` | use `charId` in your own tables |
| `logout(src)` | back to the selection |
| `getMoney(src, account)`, `addMoney` / `removeMoney(src, account, amount, reason, requestId?)` | new money, or money that leaves the game |
| `transfer(from, to, amount, reason, requestId?)` | sides: `{ player \| charId, account }` or `{ group }`; both balances change or none |
| `getGroupMoney(group)` | |
| `registerGroup(name, definition)`, `getGroup(src, name)`, `getGroups(src)` | the definition is like those in `config/groups.lua` |
| `getGroupInfo(name)`, `getGroupMembers(name)` | label, type and grades; everybody in it, also who is away: `charId`, `name`, `grade` |
| `setGroup(src \| { charId }, name, grade)` | grade 0 removes |
| `setDuty(src, name, onDuty)`, `countOnDuty(name)`, `hasPermission(src, name, permission)` | |
| `getMetadata` / `setMetadata(src, key, value)` | clients see only the keys in `Config.PublicMetadata` |
| `getStatus` / `setStatus` / `addStatus(src, name, value)` | 0 to 100 |
| `createVehicle(owner, model, { garage, plate?, type?, props? })` | returns id and plate; owner: `{ charId }` or `{ group }` |
| `spawnVehicle(id, vec4)`, `storeVehicle(id, garage, props?)` | an owned vehicle is in the world once at most |
| `getVehicle(id)`, `getVehicles(owner)` | `plate`, `model`, `type`, `garage`, `props`, owner; `entity` while it is out, `lost` after it vanished from the world |
| `getVehicleId(entity)`, `setVehicleOwner(id, owner)`, `setVehicleGarage(id, garage)`, `deleteVehicle(id)` | |

Client: `Core.getCharacter()`, `Core.onLoaded(function(character) end)`, `Core.onUnloaded(function() end)`.

`requestId` makes a payment safe to repeat: a second call with the same id is refused.

### Events on the server

| Event | Arguments |
|---|---|
| `{{name}}:characterLoaded`, `:characterUnloading`, `:characterUnloaded` | src, charId |
| `{{name}}:groupChanged` | src, name, grade, old grade |
| `{{name}}:dutyChanged` | src, name, on duty |
| `{{name}}:moneyChanged` | src, account, balance, change, reason |
| `{{name}}:groupMoneyChanged` | group, balance, change, reason |

### Hooks

`lib.registerHook('{{name}}:<hook>', function(payload) return false end)` refuses before anything happens: `connecting` (ban list, whitelist), `characterCreate`, `groupChange`, `transfer`.

### State bags

`Player(src).state.name`, `.job` (`name`, `label`, `grade`, `gradeLabel`, only on duty) and the public metadata. Clients cannot write them with `sv_stateBagStrictMode`.

## How it keeps data right

- The database decides about money. A transfer is one transaction with its row in the ledger; memory follows afterwards.
- Every character and every account has a lock, so a save, a load and a transfer never overlap, also after a quick reconnect.
- Characters are saved every `Config.SaveMinutes` minutes, when they leave, one minute before a scheduled restart of txAdmin and when the resource stops. If the database is away, the last save is repeated until it works.
- After a restart of the core, players go on where they are.
