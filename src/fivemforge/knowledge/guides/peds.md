---
title: Add-on peds
summary: A ped model as its own resource: the files it needs, peds.meta, spawning and playing it, menus, limits, and why it is invisible or crashes
group: people
keywords: ped, addon ped, custom ped, peds.meta, streamed ped, packed ped, yft, ymt, npc model, skin, character model, SetPlayerModel, CreatePed, PED_METADATA_FILE, animal, custom character, ped pack
runs: yes
---
```bash
fivemforge ped find cop --gender female                                      # who/role, gender, voice, walk, build
fivemforge ped view s_m_y_cop_01 ig_bankman player_zero --out peds.png       # single-outfit front 3/4 sheet
fivemforge ped scan server --out npcs.png --range 0-15                       # NPCs of all scripts: place, scenario, unknown names
fivemforge ped new downloaded_ped --name my_guard --out resources/my_guard   # renames, writes peds.meta and the manifest
fivemforge ped info resources/my_guard                                       # parts, textures, props, triangles
fivemforge ped check resources                                               # missing files, names used twice
fivemforge asset view resources/my_guard/stream/my_guard.ydd                 # look at it (all variants at once)
```

`ped view` draws up to 16 at once and `--closeup` head and shoulders; it names those it could not find. `ped scan` prints as many rows as fit and says how many more there are.

A single-player replacement (the files of `ig_bankman`) becomes a ped of its own with `--name`: nothing of the game is replaced, and two such packs do not collide. `ped new` takes the `peds.meta` that came with the model when there is one and writes a complete one when not.

## The files

| File | What |
|---|---|
| `name.yft` | skeleton and physics |
| `name.ymt` | which parts and textures exist |
| `name.ydd` + `name.ytd` | packed ped: all parts in one file each. Most NPCs |
| `name/uppr_000_u.ydd`, `name/uppr_diff_000_a_uni.ytd` ... | streamed ped: a file per part, `name^uppr_000_u.ydd` in a resource. Many variants, as the freemode peds |
| `name_p.ydd` + `name_p.ytd`, or `name_p/` | hats and glasses, when it has any |
| `peds.meta` | the entry that makes it a ped: skeleton family, walk, voice, relationship group |

A streamed ped has `^` in its file names. On a server with more than 10 slots those load only with a paid plan on the server key (policy `subdir_file_mapping`); a packed ped always loads.

An animal needs the `peds.meta` it came with, because its skeleton, movement and capsule belong to the species.

## Playing and spawning it

```lua
-- client
---@param name string
---@return boolean
local function become(name)
    local model = joaat(name)
    if not IsModelInCdimage(model) or not IsModelAPed(model) then return false end -- not there, or no ped

    RequestModel(model)
    local waitUntil = GetGameTimer() + 10000
    while not HasModelLoaded(model) do
        if GetGameTimer() > waitUntil then return false end
        Wait(0)
    end

    SetPlayerModel(PlayerId(), model)
    SetPedDefaultComponentVariation(PlayerPedId()) -- without this a new model is often invisible
    SetModelAsNoLongerNeeded(model)
    return true
end

RegisterNetEvent('my_guard:client:become', become)
```

- `SetPlayerModel` makes a new ped: read `PlayerPedId()` again, and give weapons, armour and health back.
- NPCs that everybody sees belong on the server: `CreatePed` there, `fivemforge guide npcs`.
- Who may play which ped is for the server to decide. A client can call `SetPlayerModel` with anything, so a script that gives something for being a ped checks `GetEntityModel(GetPlayerPed(source))` itself.

## Menus

| Menu | Where the name goes |
|---|---|
| illenium-appearance | `shared/peds.lua`, a `peds` list in `Config.Peds.pedConfig`; the entry can be limited with `jobs`, `gangs`, `aces` or `citizenids` |
| vMenu | `config/addons.json`, list `peds` |
| own | `lib.registerContext` with a server callback that checks the choice |

Clothing menus show components of any ped; their add-on clothing is for the two freemode peds only.

## Something is wrong

| Symptom | Cause |
|---|---|
| `IsModelInCdimage` is false | the name in `peds.meta` differs from the files, `PED_METADATA_FILE` is missing in the manifest, or the player joined before the resource started |
| invisible | `SetPedDefaultComponentVariation` missing; a streamed ped with the server plan above; `.ymt` that names parts the files do not have: `fivemforge ped check` |
| odd walk or no movement | the entry has the movement clip set of another gender or skeleton: `ped new --gender`, or the `peds.meta` the model came with |
| hats float or are missing | `PropsName` in `peds.meta` is not the name of the prop files |
| Enhanced crashes with the sixth add-on ped | `increase_pool_size "MaxExtraPedModelInfos" 100` in `server.cfg` |
| works alone, looks like another ped together with a second pack | both use the same name; the one loaded last wins: `ped new` with another `--name` |

For comparison: a passer-by of the game such as `a_f_y_bevhills_01` has 26,000 triangles over all its variants. A downloaded ped with 150,000 is seen by everybody around it: `fivemforge ped info` counts.
