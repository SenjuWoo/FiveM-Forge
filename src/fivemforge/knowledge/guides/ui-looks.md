---
title: Looks: seven faces for pages, and blur behind them
summary: Which look fits which place, how to change it or make an own one, the parts of the kit, and what really blurs the game behind a page
group: ui
keywords: look, theme, skin, style, signs, glass, noir, terminal, paper, street, arcade, blur, frosted glass, backdrop-filter, TriggerScreenblurFadeIn, CfxGameViewRenderer, kit.css, look.css, accent colour, brand
---
Pages the forge makes share one kit: windows, lists, forms, slots, a wheel, tables, charts, toasts. What they look like is in one file, `web/kit/look.css`, with its fonts. `fivemforge new page <name> --look noir` starts with a look, `fivemforge ui wear noir --into <resource>` changes it later, `fivemforge ui <resource> --look all --size 1920x1080` shows a page in all seven without changing it.

## Which one

| Look | What it is | Fits |
|---|---|---|
| `signs` | road signs: enamel, a white line inside the edge, highway letters | shops, garages, jobs, city services |
| `glass` | quiet, round and light, the game shines through | phones, modern menus, spawn, settings |
| `noir` | black lacquer, gold hairlines, a serif | clubs, casino, tailor, choosing a character |
| `terminal` | green on black, one width for all letters, no corners | police computer, hacking, dispatch, logs |
| `paper` | printed paper, ink, stamps | licences, court, pawn shop, receipts, newspaper |
| `street` | poster letters, a hard slant, one shouting colour | crews, black market, racing, tuning |
| `arcade` | thick ink lines, candy colours, buttons that stand out | games, records, events, fun |

One server needs one or two, not seven: one for what the city offers, one for what it hides. Pages of one place share a look.

## Change it a little

- One colour: `Config.Accent = '#ff5a1f'` in `config/shared.lua`. The letters on it turn black or white by themselves.
- More: the variables at the top of `web/kit/look.css`. `--bg`, `--up`, `--text`, `--muted` are the surfaces and letters, `--accent` and `--on-accent` the thing to press, `--r1` to `--r3` the corners, `--display` and `--body` the fonts.
- After each change `fivemforge ui <resource>`: it measures the contrast of every text.

An own look is a copy of that file. Change what makes it different, not only colours: how the title stands, what a tab does when it is on, whether edges are cut, round or torn. Three such decisions, and everybody sees which server it is. Use only the variables and the `k-` classes, then it fits every page of the kit.

## Parts of the kit

`web/kit/parts.js` has `win` (window), `tabs`, `table`, `chart`, `search`, `stepper`, `toast`, `ask` (a question before something is lost), `face`, `art` (picture of an item, or an icon), `empty`, `settingsForm`. Beside it: `grid.js` (slots to drag things between), `wheel.js`, `map.js`, `sound.js`, `glass.js`. Each file says at its head how it is called. `web/kit/nui.js` carries messages, callbacks, texts, settings, keyboard and controller: `listen`, `post`, `t`, `onBack`, `focusFirst`.

A page only gets the parts its kind uses. To see one at work, make a page of that kind: `panel`, `tablet`, `shop`, `dialog`, `inventory`, `records`, `scoreboard`, `wheel`, `lock`, `sign`, `toasts`, `map`.

Icons: `fivemforge ui icons car` finds line icons, `fivemforge ui icons add car key --into <resource>` puts them into `web/kit/icons.js`.

## Blur

`backdrop-filter: blur()` blurs what the page itself has drawn below. The game is not part of the page, so nothing happens in the game, although a normal browser shows a pretty picture. Two ways work:

1. **The whole game.** In the client script `TriggerScreenblurFadeIn(250.0)` when the page opens and `TriggerScreenblurFadeOut(250.0)` when it closes, also when the resource stops. The pages of the forge do it with `Config.Blur = true`, or `Page.blur(true)`. It is right for a menu that takes the whole attention.
2. **Only behind the plate.** FiveM for GTA V Legacy hands a page the picture of the game through WebGL (`CfxGameViewRenderer`). `web/kit/glass.js` draws it small, blurs it and lays it behind the plates you name:

```js
import { glass } from "./kit/glass.js";
const end = glass(document.querySelectorAll(".k-win"), { blur: 26, dim: 0.45, rate: 30 });
// when the page closes:
end();
```

It works on the graphics card for as long as it runs: end it when the page closes, keep `rate` at 30, use it for one page at a time and not for a HUD. Where the picture is missing, the plate turns solid and stays readable.

`fivemforge ui` shows the first way only when your script asks for it (scenarios with `live`) or when a scenario says `"blur": true`, and reports a `backdrop-filter` that would do nothing. How either looks and what it costs on your server only the game can tell.
