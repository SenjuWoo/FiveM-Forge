---
title: Appearance: saving looks, uniforms, illenium-appearance, repairing saved clothes
summary: How each clothing script saves a look, why saved clothes change after an update and how to repair them, job uniforms, and recipes for illenium-appearance and ESX
group: people
keywords: appearance, skin, outfit, outfits, uniform, job clothes, eup, illenium-appearance, fivem-appearance, qb-clothing, skinchanger, esx_skin, playerskins, save skin, wardrobe, locker, reload skin, wrong clothes after update, clothing migration, drawable numbers changed, head blend, naked after spawn
runs: yes
---
| You want | Do |
|---|---|
| uniforms for jobs, by grade, from lockers | `fivemforge new outfits <name>` |
| saved clothes are wrong since an update or a new pack | `fivemforge new clothing-migrate <name>`, see [migrate](#migrate) |
| a clothing shop, barber, tattoos, character creation | illenium-appearance (ox_lib; ESX, QBCore, Qbox, ox_core). It replaces qb-clothing, esx_skin and skinchanger, so stop those |
| a forced look for a while: prison, hospital, event | `setRequiredAppearance`, below |

## Who saves what

| Script | Table, column | A piece is saved as |
|---|---|---|
| illenium-appearance 6 | `playerskins.skin`, on ESX `users.skin`; `player_outfits`, `management_outfits` | `drawable`, and beside it `collection`, `localIndex`, `collectionDrawable` |
| older illenium, fivem-appearance | the same | `drawable`: a number that moves |
| qb-clothing | `playerskins.skin`, `player_outfits.skin` | `torso2.item`: a number that moves |
| skinchanger, esx_skin | `users.skin` | `torso_1`: a number that moves |

The game numbers the drawables of a slot through all collections: its own, its updates, then your packs. One update or pack more, and everything behind it moves. Collection and local index stay. illenium-appearance 6 uses them while `collectionDrawable` equals `drawable`, so a script that changes `drawable` alone still works.

Your own code: read with `GetPedCollectionNameFromDrawable` and `GetPedCollectionLocalIndexFromDrawable` (props: `...FromProp`), put on with `SetPedCollectionComponentVariation` and `SetPedCollectionPropIndex`. `client/clothes.lua` of the `outfits` template has both directions, tested.

## migrate

`fivemforge new clothing-migrate <name>` makes a resource that converts what is in the database, for all scripts in the table above.

1. While clothes are right: `/clothes learn before` in the game. It stores which number belongs to which collection.
2. Change packs or game build, restart. After `fivemforge clothing merge` or a rebuild put its `remap.json` into `data/`.
3. `/clothes learn after` in the game, then leave.
4. Server console: `clothes preview`, then `clothes apply` with nobody connected. `clothes undo <run>` puts everything back.

Forgot step 1 and only the game build changed? After step 3: `fivemforge clothing before <name>/data/after.json --build <old build>`. When packs changed too and nobody knows the old order, the old numbers cannot be told apart any more; a database backup does not help, an old copy of the server folder does: start it once and do step 1 there.

## illenium-appearance from the server

```lua
-- server
local appearance = exports['illenium-appearance']

---A piece by collection. illenium-appearance looks at collection and index while drawable equals collectionDrawable;
---without that clothing pack the player wears drawable 0.
local function piece(slot, collection, index, texture)
    return { component_id = slot, drawable = 0, texture = texture, collection = collection, localIndex = index, collectionDrawable = 0 }
end

local PRISON <const> = {
    [`mp_m_freemode_01`] = { piece(11, 'male_heist', 2, 0), piece(8, '', 15, 0) },
    [`mp_f_freemode_01`] = { piece(11, 'female_heist', 2, 0), piece(8, '', 14, 0) },
}

---Forces the clothes until free() runs. The saved look is never touched, and shops and outfits stay closed meanwhile.
---@param src integer
---@return boolean
local function imprison(src)
    local components = PRISON[GetEntityModel(GetPlayerPed(src))]
    return components ~= nil and appearance:setRequiredAppearance(src, { components = components }) == true
end

---@param src integer
local function free(src) appearance:setRequiredAppearance(src, nil) end

exports('imprison', imprison)
exports('free', free)
```

It ends when the player leaves or illenium-appearance restarts: set it again on load. Other server exports: `getPlayerAppearance(source or character id, model?)`, `setPlayerAppearance(source, appearance)` (saves for good), `allowAppearanceEdit(source, seconds)` before a character creation of your own; without it the server drops changes of face and model.

## illenium-appearance on the client

```lua
-- client
-- After the saved look was put on (character load, /reloadskin): the place for what your script adds to the ped.
AddEventHandler('illenium-appearance:client:appearanceApplied', function(_, source)
    if source == 'load' or source == 'reloadSkin' then TriggerEvent('mybadge:client:refresh') end
end)

RegisterNetEvent('mybadge:client:wardrobe', function()
    exports['illenium-appearance']:startPlayerCustomization(function(look)
        if look then TriggerServerEvent('illenium-appearance:server:saveAppearance', look) end -- nil: left without saving
    end, { components = true, props = true, enableExit = true })
end)
```

The server checks what it saves: outside of creation, shops and `/pedmenu` it keeps clothes and props only.

## ESX with skinchanger

| Need | Call |
|---|---|
| look of the player | `TriggerEvent('skinchanger:getSkin', function(skin) ... end)` |
| clothes on top of a look | `TriggerEvent('skinchanger:loadClothes', skin, { torso_1 = 55, torso_2 = 0 })` |
| the saved look again | `ESX.TriggerServerCallback('esx_skin:getPlayerSkin', function(skin) TriggerEvent('skinchanger:loadSkin', skin) end)` |

Fields: `tshirt` 8, `torso` 11, `decals` 10, `arms` 3 (no `_1`), `pants` 4, `shoes` 6, `mask` 1, `bproof` 9, `chain` 7, `bags` 5; props `helmet` 0, `glasses` 1, `ears` 2, `watches` 6, `bracelets` 7; `_1` is the drawable, `_2` the texture, `sex` 0 is male.

## Something is wrong

| Symptom | Cause |
|---|---|
| naked or default ped after spawn | two scripts load the skin, or `SetPlayerModel` ran after it. One appearance script only; put clothes on after the model |
| face changes, tattoos gone | something set the model or the head blend after the skin was loaded; wait for `HasPedHeadBlendFinished(ped)`, then overlays, then tattoos |
| uniform gone after respawn or `/reloadskin` | the saved look was loaded over it: `exports['<outfits resource>']:reapply()`, or react to the event above |
| clothes right for the player, wrong for others | the other client has not loaded the pack: it joined before the resource started |
| arms missing or through the sleeve | slot 3 (`uppr`, `arms`) does not fit the top |
| a ped of the story cannot be seen | `SetPedDefaultComponentVariation` missing, or called only for the two freemode models: `check` says `PED-BARE` |
| choosing or saving such a ped fails: `exception at address`, native 262b14f48d29de80 | it has fewer parts than a freemode ped and answers -1 for the rest; `SetPedComponentVariation` with -1 throws, and some add-on peds throw at the piece they already wear. Skip numbers outside of 0 to `GetNumberOfPedDrawableVariations - 1` and what is on already |
