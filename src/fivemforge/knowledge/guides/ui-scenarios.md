---
title: Scenarios: play a page and photograph it
summary: The JSON files in tests/ui that click, type and check a page at every size, alone or with the real scripts behind it
group: ui
keywords: scenario, tests/ui, screenshot, picture of the page, click, shot, called, live, record, languages, loadscreen, callback answer, fivemforge ui
---
A scenario is a JSON file in `tests/ui/`. All of them run at every size; a finding is reported once with its sizes.

```json
{
  "title": "Buy two items",
  "callbacks": {
    "ready": {"reply": {"items": [{"id": "bread", "price": 4}]}},
    "buy": {"reply": {"ok": true}, "after": 300, "send": [{"action": "balance", "value": 40}]}
  },
  "steps": [
    {"called": "ready"},
    {"send": {"action": "open"}},
    {"see": "#shop"},
    {"click": "text=Bread"},
    {"called": "buy", "with": {"id": "bread"}},
    {"shot": "bought"},
    {"press": "Escape"},
    {"gone": "#shop"}
  ]
}
```

| Step | Does |
|---|---|
| `send` | a message, as `SendNUIMessage` sends it |
| `click`, `rightclick`, `hover`, `drag` with `by: [x, y]` or `to` a target, `scroll` with `by` | the mouse on a target |
| `touch`, `swipe` with `by: [x, y]` | a finger |
| `type` with `into`, `press` with `times` | the keyboard: `Escape`, `Tab`, `Shift+Tab`, `ArrowDown`, `a` |
| `hold` with `over`, `down`, `up` | a key for some milliseconds; a key that stays down |
| `pad` | a button of the controller, as the pages of the forge get it: `up`, `accept`, `back`, `next` |
| `play` | a game of the kit plays itself for so many milliseconds, then stands still until the next key: the picture is always the same |
| `see`, `gone`, `text`, `focused`, `js` | must be true within 6 seconds, or `within` milliseconds |
| `called` with `with` and `times`, `not_called` | what the page has sent |
| `sound` | this sound was played: `success`, or a file |
| `wait`, `shot` | milliseconds; a picture together with the layout checks |
| `load` with `over` | loading screens: progress up to this fraction |

A target is a CSS selector or `text=...`. An answer can be `{"reply": ...}`, `{"status": 404}` or `{"never": true}`, `after` milliseconds. At the top: `focus` (whether the page has it; guessed from the steps), `radar` (draws the minimap), `blur` (the game behind the page is blurred; with `live` your scripts decide), `closes: false` for a page that Escape does not close, `page: "loadscreen"` with `handover`, the values the server hands to a loading screen, and `languages: ["de-DE", "en-US"]`, what the page reads from `window.nuiSystemLanguages`: the languages of the player's Windows, the wanted one first.

## Live

`"live": true` runs the real client and server scripts in the simulator behind the page: messages come from the script, callbacks go to it. Open the page with `{"command": "notes"}` instead of `send`, and change the world with Lua: `{"lua": "player:setCoords(25.7, -1347.3, 29.5)"}` (`player` and `sim` as in `fivemforge test`). 

`live` can be an object that sets up the world, with the words of `Sim.new` in `fivemforge guide test-api`: `items`, `jobs`, `files`, `convars`, `sql`, and `players`, `framework`, `lua`. The last one runs after the players joined and before the page is loaded:

```json
{"live": {"framework": "qbox", "items": ["fishing_rod"], "lua": "player:login({ job = 'police', items = { fishing_rod = 1 } })"}}
```

`fivemforge ui . --command notes` does this without a file. `--record tests/ui/notes.json` saves what the script really sent and answered as a plain scenario, so the page can be worked on alone and still gets true data.

## Menus of ox_lib

A script without a page of its own that opens menus, dialogs or progress bars of ox_lib: `"page": "ox_lib"` with `"live": true` plays on the real page of ox_lib, and `{"click": "text=Sultan"}` picks the entry. Without a file: `fivemforge ui . --command garage`.
