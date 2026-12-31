---
title: Interfaces: pages, messages, callbacks, focus
summary: The contract between a client script and its page, who has the mouse, what it costs, and how to prove a page works without the game
group: ui
keywords: nui, ui_page, SendNUIMessage, RegisterNUICallback, SetNuiFocus, SetNuiFocusKeepInput, GetParentResourceName, fetch, cb, react, vite, html, menu, tablet, cursor stuck, escape, scenario, localStorage
runs: yes
---
A page is a normal web page in a transparent frame over the game. `fivemforge new page <name> --kind panel|tablet|shop|dialog|inventory|records|scoreboard|wheel|lock|toasts|map|sign --look <look>` starts from a finished one (`fivemforge guide ui-looks`; panel, tablet, shop and dialog also with `--set stack=react`: React, TypeScript and Vite). `new hud`, `new loading-screen`, `new phone-app`, `new phone-game` and `new arcade-game` make the others. `fivemforge ui <resource>` opens the page without the game and takes pictures.

## Manifest

```lua
fx_version 'cerulean'
game 'gta5'
client_script 'client.lua'
ui_page 'web/index.html'
files { 'web/index.html', 'web/*.css', 'web/*.js', 'web/fonts/*.woff2' }
```

One `ui_page`, and every file the page loads in `files`, itself included. With `cerulean` the page runs at `https://cfx-nui-<resource>/`, so requests to `http://` are blocked. A path that starts with `/` means the top of the resource, not the folder of the page: Vite needs `base: './'`.

## Script and page

```lua
-- client
local open = false

local function show(on)
    open = on
    SetNuiFocus(on, on)
    SendNUIMessage({ action = on and 'open' or 'close' })
end

RegisterCommand('notes', function() show(not open) end, false)
RegisterKeyMapping('notes', 'Open the notes', 'keyboard', 'F7')

RegisterNUICallback('close', function(_, cb)
    cb({})
    show(false)
end)

RegisterNUICallback('save', function(data, cb)
    if type(data.text) ~= 'string' or #data.text > 500 then return cb({ ok = false }) end
    SetResourceKvp('note', data.text)
    cb({ ok = true })
end)
```

```js
const post = (name, data = {}) =>
  fetch(`https://${GetParentResourceName()}/${name}`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(data) }).then((r) => r.json());

window.addEventListener("message", ({ data }) => {
  if (data.action === "open") document.body.hidden = false;
  if (data.action === "close") document.body.hidden = true;
});
window.addEventListener("keydown", (event) => event.key === "Escape" && post("close"));
```

- `cb` answers with **exactly one value**. `cb()`, `cb(a, b)` and a way out of the function without `cb` answer nothing: the `fetch` waits forever. `cb({})` arrives as `[]`, because an empty Lua table is an empty list.
- A message sent before the page listens is lost. Let the page post `ready` when its listener is there, and send the first data in the answer.
- A message with NaN or infinity in it is dropped as a whole. Check the divisor: `max > 0 and value / max or 0`.
- What crosses is JSON: a `vector3` becomes `{x, y, z}`, functions do not cross.
- A state like `saving = true` has to end on every way, also when the answer is an error or never comes: `try { ... } finally { saving = false }` and a limit of time. Else the page is locked until the player joins again.
- A page that asks twice within the rate limit of the server gets a "no" as its last answer and shows that one. Ask once, or keep the good answer.
- An unknown callback is a 404. On Enhanced, only the page of a resource may call its callbacks (403 for others) unless its manifest says `nui_callback_strict_mode 'false'`.
- Every callback can be called by the player with any value, from the developer tools. It is a wish. The server checks place, price, amount and rights: `fivemforge guide security`.
- Names, chat and item labels from others go into the page with `textContent`, never `innerHTML`.

## Focus

`SetNuiFocus(keyboard, mouse)` gives the page the input; the player then cannot move and cannot open the pause menu. So every open page needs a way out: Escape, a visible button, and the script itself when the player dies or is arrested. Call `SetNuiFocus` in one place only.

- Every resource holds its own focus. The mouse is free again only when all have let go; a resource that stops lets go by itself.
- `SetNuiFocusKeepInput(true)` lets the game hear the keys too. Then disable the controls that would shoot or steer, every frame, and only while the page is open.
- The Escape that closes the page can open the pause menu a moment later. Disable controls 199 and 200 for about 250 ms.
- A controller is not a keyboard: read it in the script (`IsDisabledControlJustPressed`) and send its direction to the page. The templates do that in `client/page.lua`.

A player who is stuck with a cursor: a page that crashed before it could close, or `true` without `false`. `fivemforge check` finds the second, `fivemforge ui` both.

## What the browser can do

| | FiveM for Legacy | FiveM for Enhanced |
|---|---|---|
| Browser | Chromium 144 | Chromium 103 (June 2022) |
| Missing there | | `:has()`, container queries, `dvh`, nesting, `color-mix()`, `oklch()`, `translate:` `scale:` `rotate:` as properties, `toSorted`, `Object.groupBy`, popover, view transitions |

- Build with `target: 'chrome103'`. Tailwind 4 writes `translate:`, `scale:`, `rotate:` and `oklch()`, and no build turns the first three into `transform`: `translate-*`, `scale-*` and `rotate-*` do nothing there. Centre with `inset-0 m-auto` or `grid place-items-center`, write `transform-[scale(1.05)]`, and look at the page with `--edition enhanced`.
- What a page may ask, on Legacy: any `https://` address and the callbacks of its own resource. This PC (`localhost`, `127.0.0.1`) and the home network (`192.168.x.x`, `10.x.x.x`) are refused: the browser wants a permission and FiveM denies it without asking. Hand the data to Lua with a callback and send it with `TriggerLatentServerEvent`, also for a program of your own on the server's PC. Chromium 103 (Enhanced) still lets such requests through. Both seen in the browsers alone, not in the game.
- `hidden` as a property works on HTML elements only. On an `<svg>` use `el.toggleAttribute("hidden", on)` and `svg[hidden] { display: none }`.
- `alert`, `confirm`, `prompt`, new windows and downloads are blocked on both.
- mp3, ogg, opus, wav, flac, m4a, webm and mp4 with H.264, VP9 or AV1 play on both; HEVC does not. Video is decoded by the processor and costs frames.
- `localStorage` is on the player's disk and shared by all servers whose resource has the same name. Good for a volume. For settings use `SetResourceKvp`, for anything of value the server.
- Ship libraries and fonts with the resource. A CDN that is slow or gone is a broken page, and files of another resource may come late: `fivemforge guide reload`.
- Fonts are binary: copy or download `.woff2`, `.ttf` and `.otf` files in binary mode, never through a text editor or line-ending conversion. A WOFF2 cut 1–2 bytes short is refused by the browser (`Failed to decode downloaded font`); `fivemforge check` reports it as `FONT-WOFF2` and padding bytes do not repair it — copy the file again.

## Cost

A page that shows nothing must do nothing. Hidden means `display: none` or `hidden`, not `opacity: 0`, and no timer, no `requestAnimationFrame` loop, no endless animation behind it.

- Send what changed, when it changed. A HUD needs ten messages a second at most, a menu none.
- Move by time, not by picture: a screen shows 60, 144 or 240 of them. `fivemforge ui <resource> --hz 60,144,240`, `fivemforge guide games#speed`.
- Animate `transform` and `opacity`. Width, height, top, shadows and filters are painted again in every frame.
- `backdrop-filter: blur` cannot blur the game, only the page itself, and costs anyway. What does blur the game: `fivemforge guide ui-looks#blur`.
- Long lists: show the rows that are visible.

## The loop

1. `fivemforge new page <name>`, or `fivemforge ui <resource> --new` for a page that exists.
2. `fivemforge ui <resource>`; exit 1 means a step or a check failed.
   A scenario is a JSON file with steps such as `{"click": "text=Buy"}`: `fivemforge guide ui-scenarios`.
3. Open the pictures in `look_at`. Red marks are findings; everything a machine cannot judge you judge: `fivemforge guide ui-design`.
4. Change, repeat. `--size 1920x1080` with a scenario name is quick; all four sizes before you finish. `--scene street-night` or your own screenshot puts another picture of the game behind it, `--host lb` shows an app inside a phone.
5. `fivemforge ui <resource> --edition both` shows what looks different on Enhanced; then `check` and `test`.

What it does not prove: the real controller, other resources that draw at the same place, and the feel in the game.

## Compare screenshots

Run `fivemforge ui . --out before`, edit, then `fivemforge ui . --baseline before --out after --max-change 0.5`. Keep folders separate. Match scenarios, sizes and browser. Use `--reduced-motion` on both runs for animations.

`comparison` matches shots by filename, skipping sheets. Red in `.diff.png` marks pixels with a channel change above 8 of 255. Boxes exclude right and bottom edges. A single replacement size pairs at top left on the larger canvas.

Only `--max-change` makes a missing, resized or over-budget shot fail (exit 1). The percentage applies per shot. Raise `--limit` for more rows.
