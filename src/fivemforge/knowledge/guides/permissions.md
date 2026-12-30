---
title: Permissions: admins, groups, commands
summary: Who may use which command: ACE lines in server.cfg, framework groups, checks in Lua, and locking secrets to single resources
group: server
keywords: ace, add_ace, add_principal, principal, admin, group, permission, command, god, superadmin, identifier, IsPlayerAceAllowed, access denied
runs: yes
---
Two kinds of lines, kept in `permissions.cfg` on a server the forge made:

```
add_ace group.admin command allow
add_principal identifier.fivem:1234567 group.admin
```

`add_ace <who> <what> allow|deny` gives a right. `add_principal <member> <group>` puts somebody into a group. A right covers everything below it: `command` covers `command.kick`. An exception stands as its own line: `add_ace group.admin command.quit deny`.

Who can be: `group.<name>`, `identifier.<type>:<value>`, `resource.<name>`, `player.<server id>`, and `builtin.everyone` for all players.

## Make somebody admin

```
fivemforge server admin add 1                                    the player with the number 1 on the server now
fivemforge server admin add fivem:1234567 --name Sam             somebody who is not there
fivemforge server admin add discord:123456789012345678 --group mod
fivemforge server admin list
fivemforge server admin remove fivem:1234567
```

It writes the line for the framework of this server, and a server that runs takes it at once. `fivemforge live players`, the txAdmin player list or the server log shows the identifiers of everybody who has joined.

By hand, and for a server at a hoster: `add_principal identifier.fivem:1234567 group.admin` in `permissions.cfg` or `server.cfg`, and the same line in the console, where it works at once and is gone after a restart. Use `fivem:` or `discord:`; a `license:` can change since June 2026, and `ip:` changes anyway. The group of the framework, when its commands ask for it:

| Framework | Line or command |
|---|---|
| ESX | `setgroup <id> admin` in the console; saved in the database. ESX puts the player into `group.admin` itself |
| QBCore | `add_principal identifier.fivem:1234567 qbcore.god` (or `qbcore.admin`, `qbcore.mod`) |
| Qbox | `group.admin` is enough |
| ox_core | `group.admin` is enough for commands; jobs and gangs are groups in the database |

Admin rights in txAdmin are separate. They give no ACE rights, and ACE rights open nothing in txAdmin.

## Commands and checks in Lua

```lua
-- server
RegisterCommand('announce', function(source, args)
    local text = table.concat(args, ' ')
    if text == '' then return end
    TriggerClientEvent('chat:addMessage', -1, { args = { 'Server', text } })
end, true) -- true: only who has the right command.announce

RegisterNetEvent('shop:server:setPrice', function(item, price)
    local src = source
    if not IsPlayerAceAllowed(src, 'shop.manage') then return end
    if type(item) ~= 'string' or math.type(price) ~= 'integer' or price < 0 then return end
    print(('%s set %s to %d'):format(GetPlayerName(src), item, price))
end)
```

`add_ace group.admin shop.manage allow` belongs to the second one. Name rights after the resource. Check on the server: a client can hide a menu, it cannot decide who may use it.

The console has every right, and `source` is `0` there. With `ox_lib`, `lib.addCommand` takes `restricted = 'group.admin'` and adds the line itself; that needs the `resource.ox_lib` lines below.

## Resources that need rights

A resource that hands out groups or runs commands needs lines of its own, before it is started. `server create` writes what each framework needs, for example:

```
add_ace resource.ox_lib command.add_ace allow
add_ace resource.ox_lib command.add_principal allow
```

`add_ace resource.<name> command allow` lets that resource run every command, `quit` included. qb-core and qbx_core ship with that line. For any other resource name the single commands.

Rights given while the server runs stay until it stops. Whoever gives one to `player.<id>` takes it back in `playerDropped`, because Enhanced gives the id to somebody else later (Legacy does not).

## Lock a secret to the resources that need it

Every resource can read every setting, the database password included. The first `add_convar_permission` for a setting locks it to the resources that are named:

```
add_convar_permission oxmysql read mysql_connection_string
add_convar_permission qb-core read mysql_connection_string
```

- Every reader needs a line. A resource without one gets the default value and no error: it says there is no database, although oxmysql works. `check` reports a missing line as CFG-GRANT.
- Only valid in server.cfg and files it executes, not later in the console.
- Resources that query through `oxmysql` do not read the setting and need no line.

This follows the server's source code; it was not run with a licence key.

## Find out why something is denied

- `fivemforge server run "test_ace group.admin command.kick"` asks the server, `list_aces` and `list_principals` print everything.
- `Access denied for command` in F8 with a developer command such as `resmon`: that is the client's developer mode, not ACE. `fivemforge guide live-testing`.
- The line stands below `ensure`: a resource that asked at its start got the old answer.
- A `;` or a missing space in the line: `fivemforge check <server>`.
