---
title: Working with other people's scripts
summary: Phone, dispatch, keys, fuel, bank and clothing scripts: call them, ask, fall back
group: frameworks
keywords: contract, bridge, dispatch, ps-dispatch, cd_dispatch, rcore_dispatch, police alert, phone, lb-phone, npwd, mdt, housing, society, banking, fuel, vehicle keys, clothing, appearance, okokNotify, integration, compatibility, paid script
---
There is no standard for any of these. Each script has its own exports and events, they change between versions, and most servers have exactly one of a kind. So look first, then call:

```
fivemforge survey <server>                      which of them run, and an "ask" line where there are two of a kind
fivemforge api "send a police alert"            the calls, script by script
fivemforge api lb-phone                         everything known about one script, with source and date
fivemforge recipe bridge --into <resource> --set contracts=dispatch,keys
```

| What runs | Do |
|---|---|
| one script of the kind | use its call |
| two or more | ask the owner which one the players use. A phone that is installed and not used takes your mail, and nobody reads it |
| none | a fallback of your own, never an error |
| one that `api` marks with `ask`, or does not know | ask the owner for its documentation, for the installed version |

Never write a call of a paid script from memory.

## The bridge recipe

It writes one file per job and nothing for jobs you did not name. The functions look for the script when they are called, so it does not matter which resource starts first. An error in the other script becomes one line in the console, and your code goes on.

| Job | Functions | When nothing runs |
|---|---|---|
| `dispatch` | server `Bridge.alert(alert)` | false: send your own, `fivemforge recipe dispatch-alert` |
| `phone` | server `Bridge.phoneNumber(src)`, `phoneMail(src, mail)`, `phoneNotify(src, title, text)` | nil or false |
| `banking` | server `Bridge.societyBalance(name)`, `societyAdd`, `societyTake(name, amount, reason)` | nil or false: give nothing away for a false |
| `fuel` | client `Bridge.getFuel(vehicle)`, server `Bridge.setFuel(vehicle, level)` | the fuel level of the game |
| `keys` | server `Bridge.giveKeys(src, vehicle, plate)`, `removeKeys` | false |
| `clothing` | client `Bridge.openClothing()`, `reloadSkin()` | false |
| `notify` | server `Bridge.notify(src, message, kind)` | the message above the map |

The bridge talks to a phone; an app of your own inside one is `fivemforge new phone-app <name>`, guide `phone-apps`.

Two scripts of a kind: the first one in the list is used and the console says so once. `setr <resource>:<job> "<script>"` in `server.cfg` decides, and `"none"` always takes the fallback. `setr`, because the client side reads it too.

One more job later: run it again with all jobs and `--force`. That writes the files anew, so put lines you added yourself back in.

Money, items and the job of a player are not here: that is the framework, `fivemforge new bridge <name>`.

Housing and police computers are not in the recipe. Their scripts have too little in common: some give you an export for "has this player a key", some give nothing. `fivemforge api "has a key for a house"` lists what is known, the rest is a question to the owner.

## Add a script it does not know

One more line in the list of that job. The name is the folder of the resource, the function gets what the others get. Returning `false` means that the script refused.

```lua
-- in server/bridge_dispatch.lua, inside `local scripts = {`
{ 'my_dispatch', function(alert, job)
    exports.my_dispatch:Send({ title = alert.title, job = job, x = alert.coords.x, y = alert.coords.y })
end },
```

## Traps

- **A started resource is not always the original.** `qbx_vehiclekeys` answers to the name `qb-vehiclekeys`, and `qb-fuel` to `LegacyFuel` (`provide` in the manifest). A list that asks for each name with `GetResourceState` calls the same script twice. The recipe reads `provide`. The other way round, `provide` alone does not pass exports on: the resource has to register them for the old name as well.
- **ps-dispatch wants the type of a job**, `leo` or `ems`. The others want its name, `police`. With the wrong one nobody gets the alert, and nothing says so.
- **The alert of qb-policejob and qbx_police takes the place from a player.** Qbox accepts a call from the server only with that player's id. Every client can send this event: do not pay or punish because of it.
- **cd_dispatch is called on the client.** The server cannot know that the alert is true. Decide on the server, then tell that one client to send it.
- **Keys go by plate or by vehicle.** `qbx_vehiclekeys` takes the entity, most others the plate. The plate of a vehicle that the server has just made cannot be read yet: pass the one you set.
- **Fuel lies with the player who controls the vehicle.** `SetVehicleFuelLevel` is a client native. `ox_fuel` has no `SetFuel` at all, its state bag `fuel` is the value.
- **A society account is not always there.** Ask for the balance first. `qb-banking` and `esx_addonaccount` take money without looking whether it is there; the recipe compares first.
- **A notification of lb-phone holds 500 characters.** Longer texts belong in a mail.
- **Say `false`, do not guess.** When `societyTake` answers false, nothing was taken. Reward after a `true`, never before.

## Check it

`fivemforge test <resource>` runs the spec that comes with the recipe: it stands in for the scripts, so it proves your side of the call. That the real script does what its documentation says, only a server with that script shows. For a paid script say so in your report.
