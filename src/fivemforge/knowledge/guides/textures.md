---
title: Textures
summary: Pictures into game files, format and size, replacing textures from a script, saving memory
group: assets
keywords: texture, ytd, dds, png, psd, bc1, bc3, bc7, dxt1, dxt5, mipmaps, normal map, livery, skin, sprite, DrawSprite, txd, texture dictionary, retexture, billboard, blurry textures, texture memory, resize, compress, script_rt, runtime texture
runs: yes
---
## From a picture to a game file

- New dictionary: `fivemforge texture make art/ --out stream/abc_signs.ytd`. Each picture becomes a texture with the name of its file.
- Into a file that exists (ytd, ydr, ydd, yft): `fivemforge texture set stream/car.ytd car_sign_1.png --force`. The same name replaces; a ytd also takes new names.
- Out of a file: `fivemforge texture extract stream/car.ytd --png --out art`. Change, then `texture set` with the folder.
- `fivemforge texture info <picture>` says beforehand which format and size it gets and why.

png, tga, jpg, psd and dds are read. A psd needs its flattened picture (saved with maximum compatibility).

## Draw

Signs, posters, logos and patterns out of words, with a font of this PC:

```bash
fivemforge draw sign "Rosa's Bakery" --small "since 1984" --out bakery.png
fivemforge draw sign "OPEN" --style neon --prop abc_open --wide 1.2
fivemforge draw camo --colours "#4b5320,#2f3a1c,#8a7f5c,#1d1d18" --out camo.png
fivemforge draw wear bakery.png --wear 0.5 --out bakery_old.png
```

- `--style`: shop, neon, street, warning, poster, graffiti, logo, stencil. The last three are transparent around the design. `|` in the words begins a new line.
- `--colours` in the order ground, letters, extra. `--picture logo.png` puts a picture beside, above or inside the words.
- `--prop <folder>` makes a resource with it: on a wall, `--stand posts` on two posts, `--stand sticker` flat on a wall. The back lies on the wall.
- Another `--seed` is another accident: drips, patches, scratches. The same seed gives the same picture.
- Open the picture: a font may lack taste, and only you know the right spelling.

## Format and size

`texture make` decides by the pixels; `--format` and `--max` overrule it.

| Content | Format | Memory at 1024 x 1024 |
|---|---|---|
| no transparency | BC1 (DXT1) | 0.7 MiB |
| transparency | BC3 (DXT5) | 1.3 MiB |
| normal map | BC5 (ATI2) | 1.3 MiB |
| smooth gradients that show blocks in BC1 | BC7, on request | 1.3 MiB |
| `script_rt_*` | uncompressed, no mips | 4 MiB |

- Depending on the kind of file, 72 to 97 of 100 textures of the game are BC1.
- Sides are powers of two. Mips end when the short side is 4: 1024 x 512 has 8. Pictures for the screen need no mips (`--no-mips`), everything in the world does.
- Normal maps are in DirectX style: green points down. Model files (glTF, most FBX) have green up, so `map prop`, `vehicle`, `weapon` and `clothing model` turn it; `--directx` says that it points down already. Loose pictures are taken as they are; `fivemforge texture make` and `set` turn them with `--opengl`.

| Used on | Longest side | Why |
|---|---|---|
| clothing | 512; a top or mask with a print 1024 | the game's clothing is 512 throughout |
| vehicle body, livery | 1024 | in `<model>.ytd` a client shows 1024 at most with default settings (512 uncompressed) |
| livery up close | 2048 in `<model>+hi.ytd` | not capped, loaded when near |
| props, walls, floors | 512 to 1024 | about 1 in 100 of the game's dictionaries reaches 2048 |
| anything | never 4096 | props, maps, peds and weapons of the game have none |

## Show a picture on the screen

```lua
-- client
local DICT, NAME = 'abc_signs', 'logo'

CreateThread(function()
    RequestStreamedTextureDict(DICT, true)
    local stop = GetGameTimer() + 5000
    while not HasStreamedTextureDictLoaded(DICT) do
        if GetGameTimer() > stop then return print(('%s.ytd did not load'):format(DICT)) end
        Wait(50)
    end
    local hide = GetGameTimer() + 5000
    while GetGameTimer() < hide do
        DrawSprite(DICT, NAME, 0.5, 0.2, 0.2, 0.2 * GetAspectRatio(false), 0.0, 255, 255, 255, 255)
        Wait(0)
    end
    SetStreamedTextureDictAsNoLongerNeeded(DICT)
end)
```

Anything with text, buttons or more than a few pictures belongs into a page (`fivemforge new page <name>`), not into sprites.

## Replace a texture of the game

Two ways:

1. Stream a changed copy of the game's file under its own name. It holds for everything that uses the file, and only one resource on the server can do it.
2. From a script, texture by texture. Cfx marks `AddReplaceTexture` as experimental. Take it back on stop:

```lua
-- client. Both names of FROM come from `fivemforge asset info <the game's file>`
local FROM, WITH = { 'prop_signs', 'sign_a' }, { 'abc_signs', 'logo' }

CreateThread(function()
    RequestStreamedTextureDict(WITH[1], false)
    local stop = GetGameTimer() + 5000
    while not HasStreamedTextureDictLoaded(WITH[1]) and GetGameTimer() < stop do Wait(50) end
    if HasStreamedTextureDictLoaded(WITH[1]) then AddReplaceTexture(FROM[1], FROM[2], WITH[1], WITH[2]) end
end)

AddEventHandler('onResourceStop', function(name)
    if name == GetCurrentResourceName() then RemoveReplaceTexture(FROM[1], FROM[2]) end
end)
```

A page or video as a texture: `CreateDui` opens the page, `CreateRuntimeTextureFromDuiHandle` makes a texture of it, and the same replacement puts it on a model. Call `DestroyDui` on stop.

## A screen in the world

Some screens of the game are made to be drawn on: television, cinema, billboards. Their model has a texture called `script_rt_<name>`; `<name>` is what the script asks for. No page is needed, and it costs little.

```lua
-- client: writes on the televisions prop_tv_flat_01 near the player
local NAME <const>, MODEL <const> = 'tvscreen', `prop_tv_flat_01`
local AT <const>, NEAR <const> = vec3(215.0, -810.0, 30.7), 25.0

local function screen()
    if not IsNamedRendertargetRegistered(NAME) then RegisterNamedRendertarget(NAME, false) end
    if not IsNamedRendertargetLinked(MODEL) then LinkNamedRendertarget(MODEL) end
    return GetNamedRendertargetRenderId(NAME)
end

CreateThread(function()
    while true do
        local near = #(GetEntityCoords(PlayerPedId()) - AT) < NEAR
        if near then
            SetTextRenderId(screen())
            SetScriptGfxDrawOrder(4)
            DrawRect(0.5, 0.5, 1.0, 1.0, 12, 16, 24, 255)
            SetTextScale(1.0, 2.0)
            SetTextCentre(true)
            BeginTextCommandDisplayText('STRING')
            AddTextComponentSubstringPlayerName('OPEN UNTIL 22:00')
            EndTextCommandDisplayText(0.5, 0.35)
            SetTextRenderId(GetDefaultScriptRendertargetRenderId()) -- or the HUD lands on the television
        end
        Wait(near and 0 or 1000)
    end
end)

AddEventHandler('onResourceStop', function(name)
    if name == GetCurrentResourceName() then ReleaseNamedRendertarget(NAME) end
end)
```

- A model without such a texture shows nothing. In a model of your own, name the texture of the screen that way.
- All props of that model show the same picture. The prop has to be there when it is linked.
- To try in the game: put a `prop_tv_flat_01` at `AT` and walk up to it. The writing has to stand on the screen and not on yours.

A website or a video needs a page instead: `fivemforge guide text`.

## Save memory

`fivemforge check <server>` shows what is too large. `fivemforge asset optimize <resource> --max 1024` then writes a copy next to the resource with smaller, compressed and mipped textures, says what it saves and which pictures are stored several times. Look at the copy (`asset view`) before you use it.

Memory counts, not the size of the file: a 4096 x 4096 BC3 texture is a small download when it is one colour and still takes 21 MiB on every graphics card.

## It looks wrong

| Seen | Cause |
|---|---|
| black, or `asset info` says format `none` | saved as sRGB, or in a format the game does not know: `texture set` it again from the picture |
| too dark or too bright | converted by a tool that took the picture for linear light |
| bright rim around holes | the colour under the transparent pixels is white: fill it with the colour of the edge |
| lit from the wrong side | the green channel of the normal map is the wrong way round: `--opengl` for a picture, `--directx` for a model file |
| shimmers | no mips |
| client refuses a render target | `script_rt_*` must stay uncompressed: `--format RGBA` |
