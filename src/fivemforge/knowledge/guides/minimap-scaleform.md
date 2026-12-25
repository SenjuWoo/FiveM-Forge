---
title: Small map, pause map and scaleforms
summary: Own map picture and postal codes, move or enlarge the small map, button row, big message, mugshot, movies of the game, limits of own .gfx
group: ui
keywords: minimap, radar, pause map, map tiles, atlas map, postal map, postal codes, round minimap, square minimap, scaleform, gfx, instructional buttons, big message, wasted, shard, mugshot, headshot, overlay, map zoom
runs: yes
---
## Which part

| You want | Way |
|---|---|
| another picture in the pause menu, postal codes on it | `fivemforge minimap tiles`, below |
| your HUD beside or around the small map | `fivemforge guide hud#minimap` gives its box on every screen |
| the small map elsewhere or larger | `SetMinimapComponentPosition`, below |
| routes, points, areas | blips: `fivemforge guide world#blips` |
| buttons at the bottom, WASTED, a countdown | a movie of the game: `fivemforge data scaleforms <word>` lists methods and values of 336 |
| a menu, a phone, a shop | a page: `fivemforge guide ui`. Own .gfx is not worth it for new work |

## Pause map and postal codes

The map of the pause menu is six pictures, two across and three down, of 4500 m each: x from -4140 to 4860, y from 8400 down to -5100. They are `minimap_sea_0_0` to `minimap_sea_2_1` in `scaleform_generic.rpf`.

```sh
fivemforge minimap picture ./tiles --out map.png          # the tiles of your game as one picture
fivemforge minimap tiles map.png --out resources/my_map   # your picture as a resource
fivemforge minimap tiles map.png --out resources/my_map --postals postals.json
```

`postals.json` is `[{"code": "8021", "x": 215.1, "y": -810.3}]`, the list published postal resources use too. The codes are painted on the map, and the resource gets `/postal 8021`, which sets the waypoint, and the exports `nearest(coords)` and `find(code)` for dispatch and phone. Look at the preview pictures the command names. A picture that covers another area: `--shows west north east south`.

- From the third zoom level on, the game puts a drawn map over the picture. The resource sets the tiles of all levels to 0 with `SetMapZoomDataLevel`, so the picture stays. Taken from the values of the game and from common practice, not seen in the game here.
- 2048 pixels for a tile are sharp when zoomed in; six tiles of 4096 cost every player much memory.
- Only one resource can replace these files. Remove the old map first.
- The small map draws lines out of `minimap_main_map.gfx`, not these pictures.

## Move or enlarge the small map

Three parts belong together: the map, its mask and the blur behind it. Change all three alike, then switch the big map on and off once, because the game reads the values only then. The numbers are those of the game; put them back on stop.

```lua
-- client
local PARTS <const> = {
    { 'minimap', -0.0045, 0.002, 0.150, 0.188888 },
    { 'minimap_mask', 0.020, 0.032, 0.111, 0.159 },
    { 'minimap_blur', -0.03, 0.022, 0.266, 0.237 },
}

---@param right number part of the screen width
---@param up number part of the screen height
---@param size number 1.0 is the size of the game
local function radar(right, up, size)
    for _, part in ipairs(PARTS) do
        SetMinimapComponentPosition(part[1], 'L', 'B', part[2] * size + right, part[3] * size - up, part[4] * size, part[5] * size)
    end
    SetBigmapActive(true, false)
    Wait(50)
    SetBigmapActive(false, false)
end

CreateThread(function() radar(0.0, 0.03, 1.2) end)

AddEventHandler('onResourceStop', function(name)
    if name ~= GetCurrentResourceName() then return end
    for _, part in ipairs(PARTS) do SetMinimapComponentPosition(part[1], 'L', 'B', part[2], part[3], part[4], part[5]) end
end)
```

A **round or square** map also needs another mask picture: a texture dictionary of your own, put in with `AddReplaceTexture('platform:/textures/graphics', 'radarmasksm', '<your txd>', 'radarmasksm')`, plus `SetMinimapClipType(1)` for round or `0` for square, so that blips stop at the edge. Reported from published HUDs, which also tune the three parts by eye; check it at 16:9 and 21:9 in the game. `DisplayRadar(false)` hides the map, which many servers do on foot.

## Button row

The movie shows the player's own key or pad button.

```lua
-- client
local function load(movie)
    local handle, till = RequestScaleformMovie(movie), GetGameTimer() + 5000
    while not HasScaleformMovieLoaded(handle) do
        if GetGameTimer() > till then return end
        Wait(0)
    end
    return handle
end

local function call(movie, method, ...)
    BeginScaleformMovieMethod(movie, method)
    for _, value in ipairs({ ... }) do
        if type(value) == 'string' then ScaleformMovieMethodAddParamPlayerNameString(value)
        elseif type(value) == 'boolean' then ScaleformMovieMethodAddParamBool(value)
        elseif math.type(value) == 'integer' then ScaleformMovieMethodAddParamInt(value)
        else ScaleformMovieMethodAddParamFloat(value) end
    end
    EndScaleformMovieMethod()
end

local shown = false
local function buttons(list)
    shown = true
    local movie = load('instructional_buttons')
    if not movie then shown = false return end
    call(movie, 'CLEAR_ALL')
    call(movie, 'SET_CLEAR_SPACE', 200)
    for i, button in ipairs(list) do -- slot, one or more keys, then the text
        call(movie, 'SET_DATA_SLOT', i - 1, GetControlInstructionalButton(2, button[1], true), button[2])
    end
    call(movie, 'DRAW_INSTRUCTIONAL_BUTTONS', 0)
    while shown do
        DrawScaleformMovieFullscreen(movie, 255, 255, 255, 255, 0)
        Wait(0)
    end
    SetScaleformMovieAsNoLongerNeeded(movie)
end

RegisterCommand('buttons', function()
    if shown then shown = false else buttons({ { 201, 'Place' }, { 202, 'Cancel' } }) end
end, false)

RegisterCommand('won', function()
    local movie = load('mp_big_message_freemode')
    if not movie then return end
    call(movie, 'SHOW_SHARD_CENTERED_MP_MESSAGE', 'ROUND WON', '12 points', 18, 2) -- HUD colours of title and bar
    local till, out = GetGameTimer() + 4000, false
    while GetGameTimer() < till do
        if not out and GetGameTimer() > till - 400 then
            out = true
            call(movie, 'SHARD_ANIM_OUT', 2, 0.33) -- colour, seconds
        end
        DrawScaleformMovieFullscreen(movie, 255, 255, 255, 255, 0)
        Wait(0)
    end
    SetScaleformMovieAsNoLongerNeeded(movie)
end, false)
```

For a key of `RegisterKeyMapping('+place', ...)` the string is `('~INPUT_%08X~'):format(joaat('+place') & 0xFFFFFFFF)`.

## Big message

`won` in the code above shows one. Colour numbers: `fivemforge data hud-colours`. For WASTED take `SHOW_SHARD_WASTED_MP_MESSAGE` with title, text and colour of the title. Release every movie: about 40 at once are reported as the limit.

## Mugshot

```lua
-- client
local function mugshot(ped)
    local shot, till = RegisterPedheadshotTransparent(ped), GetGameTimer() + 5000
    while not IsPedheadshotReady(shot) or not IsPedheadshotValid(shot) do
        if GetGameTimer() > till then return UnregisterPedheadshot(shot) end
        Wait(50)
    end
    return shot, GetPedheadshotTxdString(shot)
end

RegisterCommand('face', function()
    local shot, txd = mugshot(PlayerPedId())
    if not shot then return end
    BeginTextCommandThefeedPost('STRING')
    AddTextComponentSubstringPlayerName('Your new licence is ready.')
    EndTextCommandThefeedPostMessagetext(txd, txd, false, 0, 'City Hall', 'Licence')
    Wait(5000)
    UnregisterPedheadshot(shot)
end, false)
```

A page shows it as `<img src="https://nui-img/TXD/TXD?1">`, with the name in place of TXD and another number each time. That works for every texture dictionary while it is loaded. The picture lives on this PC only: to keep it, let the page draw it on a canvas and send it on.

## Own .gfx

- Needs Flash 8 with ActionScript 2 and the exporter of the Scaleform SDK. The forge makes none.
- Pictures inside come from a texture dictionary: `img://txd/texture`. Filters, masks and embedded pictures do not work.
- On the maps: `AddMinimapOverlay('my_overlay.gfx')` with the file under `files`, wait for `HasMinimapOverlayLoaded(id)`, then `CallMinimapScaleformFunction(id, name)`, values as above, `EndScaleformMovieMethod()`.
- Reported as partly broken on Enhanced in December 2026: overlays and streamed .gfx. Test there, or use a page.
- `game_enableScaleformDebugLog true` in F8 prints the calls into movies.
