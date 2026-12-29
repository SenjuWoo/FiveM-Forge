---
title: Apps for phones
summary: How an app gets into lb-phone, qs-smartphone, yseries, gksphone, 17mov Phone, npwd and src-phone, what is different inside a phone, and how to put your own content in
group: ui
keywords: phone app, custom app, lb-phone, AddCustomApp, SendCustomAppMessage, qs-smartphone, yseries, gksphone, 17mov_Phone, src-phone, npwd, iframe, componentsLoaded, dating app, tinder, chat app, store app, mobile
---
A phone script shows an app as a page inside its own page, and every phone has another call for it. `fivemforge new phone-app <name> --content chat|shop|dating` makes an app that finds the running phone by itself, and opens in a phone of its own when there is none. `fivemforge new phone-game <name>` does the same with a game: `fivemforge guide games`.

## Put your own content in

| File | What |
|---|---|
| `config/shared.lua` | `Config.App`: name, text, colour; `web/icon.svg` is the picture |
| `web/<content>.js` | the views. `ask("buy", { ... })` asks the server and gives back its answer |
| `server/<content>.lua` | `function App.actions.buy(src, data) return { ... } end`, one for each question |
| `server/app.lua` | who asks, `App.text` for clean texts, `App.load` and `App.save`, `App.push(player, action, data, note)` |

Take the content that is nearest to yours, change one view, run `fivemforge ui`. `App.push` reaches an open app at once; a player who has it closed sees the note at the edge of the screen.

## The phones

| Phone | Call on the client | A message to the app |
|---|---|---|
| lb-phone | `exports['lb-phone']:AddCustomApp({ identifier, name, description, ui, icon, onOpen, onClose })` | `SendCustomAppMessage(identifier, message)` |
| qs-smartphone | `exports['qs-smartphone']:addCustomApp({ id, label, icon, category, iframe = { url } })` | none documented |
| yseries | `exports.yseries:AddCustomApp({ key, name, ui, icon, onOpen, onClose })`, after `GetDataLoaded()` is true | none documented |
| gksphone | `exports.gksphone:AddCustomApp({ name, appurl, icons, labelLangs, onOpen, onClose })` | `NuiSendMessage(message)` |
| 17mov_Phone | `exports['17mov_Phone']:AddApplication({ name, label, ui, icon, resourceName })` | none documented |
| src-phone | `exports['src-phone']:registerApp({ apiVersion, id, name, uiPage, icon })` | none documented |

`client/phone.lua` has one entry for each, written after the documentation of the phone. None of these scripts is part of the tests: they are paid or closed. So look once in yours whether the icon is there, the app opens, and it closes. F8 shows the answer of a phone that refuses. For a phone that is not in the list, read its page about custom apps and add an entry with `add` and `send`.

Where nothing is documented, the page of the resource passes messages on to its copy inside the phone (`BroadcastChannel`, in `web/kit/phone.js`).

npwd (version 4) is told on the server, `exports.npwd:RegisterExternalApp({ id, resourceName, name })`, and shows no pages: it runs `dist/web/app.js` of the resource and takes a React component from `window.__npwd_ext_<id>`. In the apps of the forge that component is a frame with the page, so nothing has to be built.

## What is different inside a phone

- The app is small: about 370 pixels wide at 1080p. `web/kit/phone.css` sizes everything after the width it gets.
- FiveM's functions are missing in the inner page: no `GetParentResourceName()`. Take the name from the address instead: `location.hostname` is `cfx-nui-<resource>`. `kit/nui.js` does that.
- `SendNUIMessage` reaches the page of your resource, not the copy in the phone. Use the call in the table.
- The page is loaded when the app opens and thrown away when it closes. Let it say `ready`, answer with the data, and keep nothing in it.
- The phone owns the focus. Never call `SetNuiFocus` for an app, or the cursor stays.
- While somebody types, the letters may also drive the car: some phones have to be told (gksphone: `InputChange(true)`).
- `alert`, new windows and downloads are blocked, as everywhere.

## Look at it

```
fivemforge ui <resource>                alone, in its own phone
fivemforge ui <resource> --host lb      inside a phone: lb, gks, qs, yseries, 17mov, npwd, frame
fivemforge test <resource>
```

`--host` puts the page into a frame of the right size, without FiveM's functions, with messages the way that phone hands them on. It is not the phone itself.

## Rules

Players write to each other here. Clean every text on the server, limit how often somebody can write, put names and messages into the page with `textContent`, and keep who wrote what for your moderators. The examples do all four.
