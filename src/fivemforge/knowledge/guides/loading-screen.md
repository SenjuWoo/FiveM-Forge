---
title: Loading screens
summary: Manifest, the events the game sends, data from the server, closing it at the right moment, music and video, and why it stays black or never ends
group: ui
keywords: loadscreen, loading screen, loadscreen_manual_shutdown, loadscreen_cursor, ShutdownLoadingScreenNui, loadProgress, loadFraction, nuiHandoverData, handover, deferrals, music, video background, stuck on loading, spinner, SendLoadingScreenMessage
runs: yes
---
`fivemforge new loading-screen <name>` writes a finished one; name, city, colours, tips and music are in `web/config.js` and `locales/`. `fivemforge ui <resource>` plays a whole join and takes pictures.

## Manifest

```lua
fx_version 'cerulean'
game 'gta5'
loadscreen 'web/index.html'
loadscreen_manual_shutdown 'yes'
loadscreen_cursor 'yes'
client_script 'client.lua'
server_script 'server.lua'
files { 'web/index.html', 'web/*.css', 'web/*.js', 'web/music/*' }
```

`loadscreen_cursor` shows the mouse. Players download the resource before they see anything: a few megabytes, not a 200 MB video. Only one resource of a server can have a loading screen that is shown.

## What the page can rely on

It runs before any script of the server, in a frame called `loadingScreen`. So `GetParentResourceName()` gives `loadingScreen` and there are no NUI callbacks to your script. Paths are relative to the page. `localStorage` works and is right for the volume.

The game sends messages; the name is in `eventName`:

| `eventName` | Fields | Meaning |
|---|---|---|
| `loadProgress` | `loadFraction` 0 to 1 | the whole way; it can go back a little, so keep the largest value |
| `startInitFunctionOrder` | `type`, `order`, `count` | a part begins: `INIT_BEFORE_MAP_LOADED`, `INIT_AFTER_MAP_LOADED`, `INIT_SESSION` |
| `initFunctionInvoking`, `initFunctionInvoked` | `type`, `name`, `idx`, `count` | one step of that part |
| `startDataFileEntries`, `onDataFileEntry`, `endDataFileEntries` | `count`; `name`, `type`, `isNew` | files of the game and of resources |
| `performMapLoadFunction` | `idx` | the map |
| `onLogLine` | `message` | text for a log |

```js
let done = 0;
window.addEventListener("message", ({ data }) => {
  if (data.eventName === "loadProgress") bar.style.transform = `scaleX(${(done = Math.max(done, data.loadFraction))})`;
});
```

## Data from the server

```lua
-- server
AddEventHandler('playerConnecting', function(name, _, deferrals)
    deferrals.handover({ name = name, online = #GetPlayers() })
end)
```

The page finds it in `window.nuiHandoverData`, with `serverAddress` added by the client. It is readable by the player: no secrets. The languages of the player's Windows are in `window.nuiSystemLanguages`.

## Closing it

Without `loadscreen_manual_shutdown` the screen goes as soon as the game has loaded, and the player looks at a falling or missing character. With it, the screen stays until a client script calls `ShutdownLoadingScreenNui()`. `ShutdownLoadingScreen()` alone is not enough.

```lua
-- client
local done = false

local function finish()
    if done then return end
    done = true
    SendLoadingScreenMessage(json.encode({ eventName = 'leave' })) -- the page fades to black
    Wait(600)
    ShutdownLoadingScreen()
    ShutdownLoadingScreenNui()
end

AddEventHandler('playerSpawned', finish)

CreateThread(function()
    while not NetworkIsSessionStarted() do Wait(500) end
    Wait(60000)
    finish() -- whatever goes wrong, nobody is locked out
end)
```

`esx_multicharacter`, `qb-core`, `qb-multicharacter` and `qbx_core` call it themselves. If your own character selection opens a page, it does so before the call.

## Music and video

Both start by themselves in the game (a normal browser waits for a click). mp3, ogg, wav and m4a play, video as webm or mp4 with H.264; HEVC does not. Start quietly (0.3), show a pause button and a volume, and remember both. The processor decodes video while the same processor loads the game: a still picture with some CSS motion makes joining faster.

## When it goes wrong

| What you see | Why |
|---|---|
| It never ends | manual shutdown, and no script calls `ShutdownLoadingScreenNui`, or the script failed before it. F8 shows the error |
| Black or white | the page or one of its files is not in `files`: `fivemforge check` |
| The old one is still there | another resource has a `loadscreen` line |
| A small spinner lies on top | `setr sv_showBusySpinnerOnLoadingScreen false` in `server.cfg` |
| No mouse | `loadscreen_cursor 'yes'` |
| No mouse in the character screen that follows | first `ShutdownLoadingScreenNui()`, then `SetNuiFocus(true, true)`; a page that took the focus before can lose it when the loading screen goes |
| The bar jumps back | show the largest `loadFraction` so far |
| The pictures are blurry | they were made smaller than the screens they are shown on. 2560 wide for a full picture, and compare at that size before you shrink a file: `fivemforge ui <resource> --size 2560x1440` |
| It ends, the picture stays black | nobody calls `DoScreenFadeIn`; look at the script that spawns the player |

`SetManualShutdownLoadingScreenNui` is in the native list, but the client prints that it is not supported. Use the manifest line.
