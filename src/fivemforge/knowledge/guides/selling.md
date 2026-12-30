---
title: Sell or give away a resource
summary: One command for the zip, texts, pictures, cover, clip and proof; then the upload, step by step
group: server
keywords: sell, store, tebex, shop page, listing, readme, install steps, support, licence, license, cover, preview, thumbnail, trailer, clip, buyers, portal, version, release candidate, publish, release
---
```
fivemforge package my_resource --shop --store "Night Market" --contact "discord.gg/..." --license personal
```

`dist/my_resource-shop/` then holds:

| File | For |
|---|---|
| `<name>-<version>.zip` | the buyer: the resource with README, INSTALL, SUPPORT and the licence inside |
| `STORE.md` | the text of the listing, with what it needs, what was checked, and the sentence about Rockstar Games |
| `pictures/` | its page as it is played through, its models, a cover of 1280 x 720, a short clip |
| `proof.html` | what was run: check, tests, a start offline as a player and as a cheater, rules it touches |
| `BEFORE-YOU-SELL.md` | the steps that are yours |

All of it is read from the resource: settings with their comments, commands, keys, languages, dependencies, SQL files. Your own `README.md` and `LICENSE` win. What the forge cannot know stands in square brackets, and `fill_in` of the answer lists it. Nothing is uploaded.

## Better before you run it

- a line `description` in `fxmanifest.lua` that says what a player can do; it becomes the text of the cover
- a comment behind every setting in `config.lua`: it becomes the table of settings
- a scenario in `tests/ui/` for every moment worth a picture: `fivemforge guide ui-scenarios`
- one test for buying, one for a cheater: `fivemforge surface <resource> --spec`

## Licence

`personal` writes four lines: one server, no resale. `mit` gives it away for everybody. `--license my.txt` takes your own text. Without the option none is written, because that is your decision.

## Escrow, Portal, shop

Which files are protected and what has to stay open: `fivemforge guide escrow`. A new version goes to the same asset, so buyers keep what they paid for. Which sales the rules allow: `fivemforge guide rules-and-listing`.

## What buyers complain about

Missing instructions first, then settings nobody explains, then dependencies nobody named, then silence after the purchase. Install your own zip once on an empty server and follow nothing but `INSTALL.md`: `fivemforge server create try --framework qbox --ready`.
