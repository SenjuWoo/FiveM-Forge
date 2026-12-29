# {{title}}

--@if content=chat
An app with rooms: everybody writes under a nickname, the messages stay after a restart, and a small number shows what is new.
--@else if content=shop
A store in the phone: basket, payment from the account, delivery after a minute, and an order waits until there is room in the pockets. The server decides prices, money and goods.
--@else
A dating app: a picture put together from parts, a deck of cards to swipe, matches when both say yes, and messages after that.
--@end

## In which phone

lb-phone, qs-smartphone, yseries, gksphone, 17mov_Phone, npwd and src-phone are found by themselves, also when they start later or restart. Without one of them `/{{ident}}` opens the app in a phone of its own.

The calls follow the documentation of each phone; the tests use stand-ins for two of them, no real phone script. So look at it once in yours: is the icon there, does the app open, does it close. When a phone refuses the app, F8 shows its answer. Another phone is one more entry at the top of `client/phone.lua`.

## Needs

--@if framework=esx
es_extended.
--@else if framework=qbcore
qb-core.
--@else if framework=qbox
qbx_core.
--@else if framework=ox
ox_core.
--@else if framework=own
`{{core}}`, the core of this server made with `fivemforge new framework`. For another core change the calls in `server/framework/own.lua`.
--@else if framework=auto
One of es_extended, qb-core, qbx_core or ox_core. The script finds the running one when it starts.
--@else
Nothing.
--@end
--@if content=shop&framework!=standalone
The items of `config/shop.lua` have to exist in your inventory.
--@else if content=shop
Every player gets a small wallet, kept in `server/wallet.lua`; replace the functions in there when you have an economy.
--@end

## Install

Put the folder into `resources` and `ensure {{name}}` into `server.cfg`.

## Settings

| Where | What |
|---|---|
| `config/shared.lua` | name, text and colour of the app, the command, the language |
--@if content=chat
| `config/chat.lua` | the rooms, how many messages stay |
--@else if content=shop
| `config/shop.lua` | goods, prices, fee, how long the delivery takes |
--@else
| `config/dating.lua` | the interests, how long texts can be |
--@end
| `web/icon.svg` | the picture on the home screen |
| `locales/` | every text; another language is one more file |

--@if content=chat
Moderators can take back any message: `add_ace group.admin {{name}}.moderate allow` in `server.cfg`. Who wrote what stands in the server console.

--@end
## Put your own content in

| File | What |
|---|---|
| `web/{{content}}.js`, `.css` | what is on the screen. `ask("name", data)` asks the server and waits for the answer |
| `server/{{content}}.lua` | one function for each question: `function App.actions.name(src, data) return { ... } end` |
| `server/app.lua` | who is asking, clean texts, saving, `App.push` to reach an open app. Stays as it is |
| `client/app.lua` | what the page knows when it opens |

What a page sends can be anything: check every value in the action, as the examples do.

Then `fivemforge ui` takes pictures of every step in `tests/ui/`, `fivemforge ui --host lb` shows it inside a phone, and `fivemforge test` runs `tests/`.
