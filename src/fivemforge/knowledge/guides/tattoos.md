---
title: Tattoos and hair fades from pictures
summary: Pictures become add-on tattoos with place, size and shop data; how to get them into illenium-appearance or your own script, and why one sits wrong or vanishes
group: people
keywords: tattoo, tattoos, custom tattoos, ped decoration, overlay, AddPedDecorationFromHashes, ClearPedDecorations, tattoo shop, shop_tattoo, PED_OVERLAY_FILE, hair fade, fade, scar, body paint, decal on skin, tattoo pack, rcore tattoos
runs: yes
---
```bash
fivemforge tattoo places                                            # 45 places: chest, upper-back, left-forearm, neck ...
fivemforge tattoo view skull.png --place left-forearm --size 14     # look first: four sides of a body
fivemforge tattoo build my_tattoos --out resources/ink              # skull@left-forearm.png, or folders named after places
fivemforge tattoo check resources                                   # also finds packs that use the same names
```

The build writes one texture per design, the overlay file with place and size, the shop data and the manifest. Files are read back and drawn on a plain body; the game itself was not run.

## Pictures

- A PNG with transparency. A drawing on white paper: `--white` makes the paper transparent and keeps the ink.
- Upright, not mirrored, natural proportions, also on arms and legs. The game's own tattoos are made this way.
- 512 x 512 like the tattoos of the game. Larger files cost memory for every player in sight; thin lines and small letters disappear either way.

`tattoos.json` in the folder holds exact wishes, and the build keeps one in the resource so that ids stay the same next time:

```json
{"name": "ink", "tattoos": [
  {"image": "skull.png", "label": "Skull", "place": "left-forearm", "size": 14, "up": 2},
  {"image": "wings.png", "label": "Wings", "place": "upper-back", "ped": "female", "price": 900},
  {"image": "fade_low.png", "label": "Low fade", "place": "hair", "fade": true}
]}
```

`size` is the height of the whole picture in centimetres, `up` moves it. `uv` and `scale` set the raw numbers of the overlay file instead.

## Into illenium-appearance

The build writes `illenium_tattoos.txt`: rows for `shared/tattoos.lua`, sorted by zone. Paste them into the lists of the same name (`ZONE_TORSO`, `ZONE_LEFT_ARM`, ...). Fades go into `ZONE_HAIR`. The server keeps only tattoos that are in this list, so start the tattoo resource first and restart `illenium-appearance` after the change.

## In your own script

```lua
-- client
local COLLECTION <const> = 'ink_overlays'

---Puts on exactly these tattoos. There is no native that removes a single one, so everything is cleared first.
---@param ped integer
---@param names string[] overlay names, for example 'ink_skull_M'
local function setTattoos(ped, names)
    ClearPedDecorations(ped)
    for _, name in ipairs(names) do AddPedDecorationFromHashes(ped, joaat(COLLECTION), joaat(name)) end
end

RegisterNetEvent('ink:client:set', function(names) setTattoos(PlayerPedId(), names) end)
```

- Store collection and name with the character, never a number.
- Names end in `_M` and `_F`: the bodies differ, so a design has a version for each.
- Put them on last: a new model has none, clothing scripts clear them, and after `SetPedHeadBlendData` wait for `HasPedHeadBlendFinished(ped)`.
- The overlay file asks the game to sync them (`bRequiredForSync`), so other players see them without an event of yours.
- Fades are decorations too. After `ClearPedDecorations` put the fade back on, or the hairline is bare.

## Something is wrong

| Symptom | Cause |
|---|---|
| tattoo does not show, no error | the overlay names in the script and in the file differ (`fivemforge tattoo info <resource>`), or the male name was used on a female ped |
| a black or white square | the picture has no transparency: `--white`, or export it as PNG with alpha |
| sits on the other arm or on the back | the zone of the menu row differs from the zone in the overlay file; `tattoo check` compares |
| players see one another with wrong tattoos once there are add-on packs | `setr game_enableStableOverlaySort true` in `server.cfg` |
| wrong ones after an update of a pack | the script stored shop ids or list positions instead of names |
| works alone, not together with another pack | two resources with the same collection or texture names: build again with another `--name` |
| new design missing for people who were online | overlay files are read when a player joins: reconnect |
