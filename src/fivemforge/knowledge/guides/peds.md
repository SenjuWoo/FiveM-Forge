---
title: Make and stream a ped
summary: Start with a picture, a mesh or game files. Build a look or an add-on, spawn it, play it and find out why it is invisible or crashes
group: people
keywords: ped, addon ped, custom ped, peds.meta, streamed ped, packed ped, yft, ymt, npc model, skin, character model, SetPlayerModel, CreatePed, PED_METADATA_FILE, animal, custom character, ped pack
runs: yes
---
```bash
fivemforge ped find cop --gender female                                      # who/role, gender, voice, walk, build
fivemforge ped view s_m_y_cop_01 ig_bankman player_zero --out peds.png       # single-outfit front 3/4 sheet
fivemforge ped view s_m_y_cop_01 ig_bankman --icons --out web/peds           # one cut-out .webp for each ped, for a menu
fivemforge ped scan server --out npcs.png --range 0-15                       # NPCs of all scripts: place, scenario, unknown names
fivemforge ped new downloaded_ped --name my_guard --out resources/my_guard   # renames, writes peds.meta and the manifest
fivemforge ped info resources/my_guard                                       # parts, textures, props, triangles
fivemforge ped check resources                                               # missing files, names used twice
fivemforge asset view resources/my_guard/stream/my_guard.ydd                 # look at it (all variants at once)
```

`ped view` draws up to 16 at once and `--closeup` head and shoulders; it names those it could not find. `ped scan` prints as many rows as fit and says how many more there are.

A single-player replacement (the files of `ig_bankman`) becomes a ped of its own with `--name`: nothing of the game is replaced, and two such packs do not collide. `ped new` takes the `peds.meta` that came with the model when there is one and writes a complete one when not.

## From an idea or an image

Choose by what has to change. A drawing or photo is a reference. A finished game pack already has the files for `ped new`.

- **Realistic person:** keep the freemode body, hands and game face. Match the face with the head blend and features, then choose hair, clothes and props. For a new garment use `clothing model`, for a print or recolour use `clothing texture` (`fivemforge guide clothing`). Put the choices in `look.json` and run `fivemforge ped compose look.json --out look`. For a custom head use `ped head` with a fitted mesh or a texture painted on the head UV layout.
- **Armoured or stylized character with a different outline:** make a textured full body in an A or T pose. Keep hands clear of thighs and feet apart. Run `fivemforge ped from body.glb --name demo_actor --gender male --out resources/demo_actor`. Inspect the fingers and face up close. Check how the weights bend shoulders, elbows and knees in the game.

`fivemforge guide ped-create` has a working look file, the optional image and 3D commands, the route without them and the checks for both.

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

## Another face or colour for a finished ped

Change the shape, not the picture. To make a face another person, move the vertices of nose, jaw, chin and ears, correct the normals with them, and tint the hair as a whole. A moustache, a scar or a cut in the brow painted into the picture of the head looks drawn on at first sight. `asset xml` and `asset bin` take the files apart and put them together again; do it in every level of detail and look at `ped view --closeup` of before and after.

A pin or a badge on a suit: delete its triangles in all levels and fill its place in the colour and the normal map from the cloth around it. First make sure that there is cloth behind it, else a hole is left.

## Something is wrong

| Symptom | Cause |
|---|---|
| `IsModelInCdimage` is false | the name in `peds.meta` differs from the files, `PED_METADATA_FILE` is missing in the manifest, or the player joined before the resource started |
| invisible | `SetPedDefaultComponentVariation` missing; a streamed ped with the server plan above; `.ymt` that names parts the files do not have: `fivemforge ped check` |
| a part is missing in the game and there in every viewer | the list of models in the `.ydd` is not in the order of their hashes; the game searches it by halves and misses some. `fivemforge ped check` names the file, `fivemforge asset repack <file> --force` sorts it. CodeWalker and FiveM-Forge before 2.4.0 wrote such files from XML |
| clients near the ped get an exception or crash | the head in the `.ydd` has no skeleton, or the ped has no head: `fivemforge ped check` says `PED-HEAD`. FiveM-Forge before 2.4.0 made such peds: make it again. By hand: `asset xml` of `.ydd` and `.yft`, copy `<Skeleton>` of the `.yft` into the head behind `</ShaderGroup>`, call it `head_000_r` and its texture `head_diff_000_a_whi`, set texId 1 and add 16 to propMask in the `.ymt`, `asset bin` |
| odd walk or no movement | the entry has the movement clip set of another gender or skeleton: `ped new --gender`, or the `peds.meta` the model came with |
| hats float or are missing | `PropsName` in `peds.meta` is not the name of the prop files |
| Enhanced crashes with the sixth add-on ped | `increase_pool_size "MaxExtraPedModelInfos" 100` in `server.cfg` |
| works alone, looks like another ped together with a second pack | both use the same name; the one loaded last wins: `ped new` with another `--name` |

For comparison: a passer-by of the game such as `a_f_y_bevhills_01` has 26,000 triangles over all its variants. A downloaded ped with 150,000 is seen by everybody around it: `fivemforge ped info` counts.
