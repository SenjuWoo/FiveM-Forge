---
title: Text of the game
summary: Notifications, help text with key labels, subtitles, loading spinner, names with AddTextEntry, text and panels in the world, own fonts
group: ui
keywords: text, notification, help text, press E, subtitle, AddTextEntry, gxt, label NULL, font, custom font, 3d text, drawtext, DrawText3D, dui, sign, floating text, colour codes, busy spinner, thefeed, advanced notification
runs: yes
---
## Which one

| You want | Cheapest way |
|---|---|
| tell one player something happened | the notification of the framework or ox_lib; the feed of the game without them |
| "press E" near a point | `lib.showTextUI`, a target resource, or help text: shown while near, gone after |
| a line of speech or a mission goal | subtitle |
| a name for a car, weapon, blip | `AddTextEntry`, once at start |
| a word above a thing | drawn text, near only; many at once: a target resource |
| a sign, a price list, a scoreboard in the world | one DUI panel |
| anything longer or that is clicked | a page: `fivemforge guide ui` |

`AddTextEntry(key, text)` replaces the gxt2 files of the story game: whatever asks for that key shows your text. Register it **once**, not in a loop, and use `~a~` for the part that changes.

## Notification, help, subtitle, spinner

```lua
-- client
AddTextEntry('SHOP_HELP', 'Press ~INPUT_CONTEXT~ to open ~a~')

local function notify(text)
    BeginTextCommandThefeedPost('STRING')
    AddTextComponentSubstringPlayerName(text)
    EndTextCommandThefeedPostTicker(false, true)
end

local function help(name) -- in a loop while the player is near
    BeginTextCommandDisplayHelp('SHOP_HELP')
    AddTextComponentSubstringPlayerName(name)
    EndTextCommandDisplayHelp(0, false, false, -1)
end

local function subtitle(text, ms)
    BeginTextCommandPrint('STRING')
    AddTextComponentSubstringPlayerName(text)
    EndTextCommandPrint(ms, true)
end

local function busy(text)
    if not text then return BusyspinnerOff() end
    BeginTextCommandBusyspinnerOn('STRING')
    AddTextComponentSubstringPlayerName(text)
    EndTextCommandBusyspinnerOn(4)
end

RegisterCommand('text_demo', function()
    notify('~g~Paid~s~ 20 dollars')
    subtitle('Bring the car to ~y~the garage~s~.', 4000)
    busy('Saving')
    SetTimeout(3000, function() busy() end) -- a bare `busy` would get a number from the scheduler
    local till = GetGameTimer() + 3000
    while GetGameTimer() < till do
        help('the shop')
        Wait(0)
    end
end, false)

AddEventHandler('onResourceStop', function(name)
    if name == GetCurrentResourceName() then busy() end
end)
```

- Colours and breaks: `~r~`, `~g~`, `~n~`, `~h~`; list: `fivemforge data text-format`. Text that a player typed goes in with `AddTextComponentSubstringPlayerName`, never glued into the entry.
- Key labels follow the player's own binding and pad: `~INPUT_CONTEXT~` for a control of the game (`fivemforge data controls`), and for your `RegisterKeyMapping('+shop', ...)` the label is `('~INPUT_%08X~'):format(joaat('+shop') & 0xFFFFFFFF)`.
- A notification with a picture: `EndTextCommandThefeedPostMessagetext('CHAR_BANK_MAZE', 'CHAR_BANK_MAZE', false, 9, sender, subject)`; the picture may also be a mugshot, see `guide minimap-scaleform#mugshot`.
- A long text is reported to be cut after about 99 letters for each value. Make the whole text the entry, or split it over several `~a~`.

## Text in the world

Drawn text lives for one frame, so it costs time in every frame it is seen, and the game knows 32 origins per frame. One loop for all places, asleep while nobody is near:

```lua
-- client
local SIGNS <const> = {
    { at = vec3(25.7, -1347.3, 30.5), text = 'Shop' },
    { at = vec3(-47.5, -1757.5, 30.4), text = 'Shop' },
}
local REACH <const>, MOST <const> = 12.0, 10

local function draw(at, text)
    SetDrawOrigin(at.x, at.y, at.z, 0)
    SetTextScale(0.0, 0.35)
    SetTextFont(4)
    SetTextCentre(true)
    SetTextOutline()
    BeginTextCommandDisplayText('STRING')
    AddTextComponentSubstringPlayerName(text)
    EndTextCommandDisplayText(0.0, 0.0)
    ClearDrawOrigin()
end

CreateThread(function()
    local near, look = {}, 0
    while true do
        if GetGameTimer() > look then -- the search runs twice a second, only the drawing in every frame
            look, near = GetGameTimer() + 500, {}
            local here = GetEntityCoords(PlayerPedId())
            for _, sign in ipairs(SIGNS) do
                if #near < MOST and #(here - sign.at) < REACH then near[#near + 1] = sign end
            end
        end
        for _, sign in ipairs(near) do draw(sign.at, sign.text) end
        Wait(#near > 0 and 0 or 500)
    end
end)
```

Names above players: `CreateFakeMpGamerTag` draws them without your loop.

## A panel in the world

A DUI is a page the game uses as a picture. Text, tables and pictures then cost one sprite per frame, however much is on it. Make it when somebody comes near, destroy it when nobody is; one page of 1024 x 512 is enough for a sign.

```lua
-- client
local AT <const>, REACH <const> = vec3(25.7, -1347.3, 31.0), 15.0
local TXD <const> = GetCurrentResourceName() .. '_panel'
local dui

local function show()
    dui = CreateDui(('nui://%s/web/panel.html'):format(GetCurrentResourceName()), 1024, 512)
    CreateRuntimeTextureFromDuiHandle(CreateRuntimeTxd(TXD), 'page', GetDuiHandle(dui))
end

local function hide()
    if dui then DestroyDui(dui) end
    dui = nil
end

CreateThread(function()
    while true do
        local wait, distance = 1000, #(GetEntityCoords(PlayerPedId()) - AT)
        if distance < REACH then
            wait = 0
            if not dui then show() end
            local size = 0.6 / math.max(distance, 1.0) -- smaller with distance, like a thing
            SetDrawOrigin(AT.x, AT.y, AT.z, 0)
            DrawSprite(TXD, 'page', 0.0, 0.0, size, size * 0.5 * GetAspectRatio(false), 0.0, 255, 255, 255, 255)
            ClearDrawOrigin()
        elseif dui then
            hide()
        end
        Wait(wait)
    end
end)

AddEventHandler('onResourceStop', function(name)
    if name == GetCurrentResourceName() then hide() end
end)
```

`web/panel.html` belongs into `files`. News goes in with `SendDuiMessage(dui, json.encode({ ... }))`, received like a NUI message; the page needs a moment first. To put the page **onto a prop**, replace the texture of its screen: `AddReplaceTexture(modelTxd, textureName, TXD, 'page')`, undone with `RemoveReplaceTexture`. It changes every prop with that texture, and the natives call it experimental. `fivemforge asset info <file>` shows texture names.

Price lists, opening hours and posters on walls come finished: `fivemforge new page <name> --kind sign --look signs`.

With ox_lib, `lib.dui:new({ url = ..., width = ..., height = ... })` does the first part.

## Own fonts

A page takes any .ttf or .woff2 with `@font-face`; that is the way for almost everything. Drawn text needs a **font library as .gfx** in `stream/`:

```lua
-- client
RegisterFontFile('my_fonts')               -- stream/my_fonts.gfx, without the ending
local FONT <const> = RegisterFontId('Bebas Neue') -- the name of the font inside

RegisterCommand('font_demo', function()
    local till = GetGameTimer() + 3000
    while GetGameTimer() < till do
        SetTextFont(FONT)
        SetTextScale(0.0, 0.8)
        BeginTextCommandDisplayText('STRING')
        AddTextComponentSubstringPlayerName('My font')
        EndTextCommandDisplayText(0.5, 0.5)
        Wait(0)
    end
end, false)
```

The forge cannot make that .gfx: it takes the exporter of the Scaleform SDK. Squares instead of letters mean that the library lacks them; the game's own fonts do too for many alphabets. Numbers of the built-in fonts: `fivemforge data fonts`.
