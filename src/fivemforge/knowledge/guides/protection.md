---
title: Protecting a server against cheaters
summary: Settings that stop cheaters
group: server
keywords: anticheat, cheater, modder, mod menu, executor, entity lockdown, sv_entityLockdown, sv_filterRequestControl, sv_protectServerEntities, strict mode, pure level, prop spam, false ban, exempt, whitelist, god mode, noclip, protection
runs: yes
---
Three layers, in the order of what they bring: server scripts that decide everything themselves (`fivemforge guide security`), settings that take whole tools away from a cheat menu (here), and detection, which always comes last. An anticheat does not repair a script that pays what the client asks for.

The behaviour below was read in the server's source (commit 7ed0acb) and is built into the simulator. It was not tried against a cheat menu.

## What stops what

| A cheater | Stopped by | What is left |
|---|---|---|
| spawns vehicles, peds, props, cages | `sv_entityLockdown relaxed` or `strict` | what your own server scripts create on request: limit it |
| pulls drivers out, takes over their vehicles | `sv_filterRequestControl 2` | empty vehicles can still be taken; `4` refuses every request |
| deletes things the server made | `setr sv_protectServerEntities true`, Legacy only | the owner can still move and damage them |
| writes states other scripts trust | `setr sv_stateBagStrictMode true` | |
| explosions, fire, giving and taking weapons, stopping others' tasks | server events you can cancel, below | |
| plays sounds for everybody | `set sv_enableNetworkedSounds false` | scripts that play sounds for others need a server event |
| changed weapon and vehicle files | `sv_pureLevel 1` or `2`; Enhanced is always pure | |
| sends your events with other values, or a thousand times | nothing but the check in your server script | `fivemforge surface <resource>` lists every door |
| teleport, speed, god mode of the own character | cannot be prevented: the player's game decides about its own character. The server can see it | `fivemforge recipe sanity-checks` |
| aimbot, seeing through walls, no recoil | nothing on the server | people who watch, recordings, player reports |
| reads client files, also encrypted ones | nothing | keep secrets, prices and codes on the server |

## Settings

`fivemforge survey <server>` compares your server.cfg with this list. Under `protection` it names the lines that are missing and, for each, the resources that would stop working.

| Line | New server | Running server | Breaks |
|---|---|---|---|
| `set sv_filterRequestControl 2` | now | now | scripts that move a vehicle with players inside from another client, some tow scripts |
| `setr sv_protectServerEntities true` | now | now | clients that delete a vehicle the server made: let the server delete it |
| `set sv_entityLockdown relaxed` | now | after the steps below | every client script that creates networked things |
| `setr sv_stateBagStrictMode true` | now, without a framework | after the steps below | client code with `state:set(key, value, true)`; pma-voice; parts of some frameworks |
| `set sv_scriptHookAllowed false` | default | default | |
| `set sv_enableNetworkedPhoneExplosions false` | default | default | |
| `set sv_pureLevel 1` | as you like | announce it | players with changed game files cannot join |

`relaxed` keeps traffic and pedestrians, `strict` ends them as well. `full` exists on Enhanced only.

**Qbox** sets the main world itself, so `sv_entityLockdown` does nothing there: `set qbx:bucketlockdownmode "relaxed"`.

## A running server, step by step

1. `fivemforge survey <server>`: the scripts that create things on the client.
2. `fivemforge recipe entity-watch --into <resource>`. It refuses nothing. After an evening with players `entitywatch` in the console shows what clients created and which script did it, encrypted scripts too.
3. Move those spawns to the server: `fivemforge recipe spawner`, for cars `fivemforge recipe spawn-vehicle`. A prop only one player needs stays on the client with `isNetwork = false`; lockdown does not touch it.
4. Try it alone: put yourself into another routing bucket and lock only that one.
5. Then the line in server.cfg.

```lua
-- server
-- /locktest: your own copy of the world with lockdown, and back. The rest of the server notices nothing.
local BUCKET <const> = 9001

RegisterCommand('locktest', function(src)
    if src == 0 then return print('Use it in the game.') end
    SetRoutingBucketEntityLockdownMode(BUCKET, 'relaxed')
    SetPlayerRoutingBucket(src, GetPlayerRoutingBucket(src) == BUCKET and 0 or BUCKET)
end, true)
```

## What surprises people

- The mode of a bucket wins over the convar. A word the server does not know is ignored without a message.
- A deleted thing makes no noise: the client script got a handle, and a moment later nothing is there. The simulator says so: `the server deleted the vehicle this client created`.
- `SetRoutingBucketPopulationEnabled(bucket, false)` ends traffic and refuses requests for control. It does not stop scripts of clients: set the lockdown mode too.
- `CreateVehicle` and `CreateObject` in a server script go through a client. Lockdown lets them pass, but a handler of `entityCreating` that refuses everything made by scripts also refuses these. `CreateVehicleServerSetter`, `CreateObjectNoOffset` and `CreatePed` need no client.
- `GetEntityPopulationType` is 0 for every prop. A filter that looks for 7 never sees a cage.
- `GetEntityScript` returns the name the client gave: a hint, no proof.
- `sv_filterRequestControl -1` prints a warning that advises setting it to 0. That opens the door again. Change the script instead, or allow one entity: `SetEntityIgnoreRequestControlFilter(entity, true)`.

## Events of the game

The server passes some actions of a client on to the others and asks you first. Cancel what no script of yours does.

```lua
-- server
local REFUSED <const> = { 'giveWeaponEvent', 'removeWeaponEvent', 'removeAllWeaponsEvent', 'clearPedTasksEvent' }
for _, event in ipairs(REFUSED) do
    AddEventHandler(event, function(sender)
        CancelEvent()
        print(('%s sent %s'):format(GetPlayerName(sender), event))
    end)
end
```

More: `explosionEvent`, `fireEvent`, `ptFxEvent`, `startProjectileEvent`, `weaponDamageEvent`. `block_net_game_event "<NAME>"` in server.cfg refuses a whole class. Log for some days before you cancel: medic and police scripts use some of them.

## With a commercial anticheat

It judges by what it sees, so it punishes your own scripts for a teleport, a heal or a special weapon unless it knows about them.

1. Do these things on the server, not on the client: most products watch the client.
2. Announce them. `fivemforge recipe exempt --into <resource>`, then `Exempt(src, 'teleport', 3000)` before `SetEntityCoords`. It raises `<resource>:exempt` on the server and closes the window again.
3. One handler of that event passes it on to your product, with the call its documentation names. Reported from public scripts: `SetTempPermission` (FiveGuard) and `tempWhitelistPlayer` (ElectronAC). The forge has neither product and did not test these.
4. Never make that event a net event, and never open a window because a client asks for it.
5. Some products drop events they do not know, which looks like a broken script. `fivemforge surface <resource>` lists the events and callbacks to allow.
6. Own checks next to it: `fivemforge recipe sanity-checks`. It writes a log and removes nobody until you set a number. Leave bans to people.
