# Rules, money, proof and sale

## What the platform allows: `check --policy`

- `fivemforge check <server> --policy` says which rules of Rockstar and Cfx.re the files touch: paid chances, selling money of the game, crypto, adverts, real brands in cars, clothes and textures, music of others, other games, names, the missing notice in a shop. Each row has the place, the rule in plain words, the document, its date and its link, and what people do about it. It is advice and never makes `check` fail.
- `--rule <id>` asks for one of them, `--pictures <folder>` puts the textures into a folder where a person can look for logos.
- `fivemforge data platform-rules`: all rules, read at the source on 2026-12-29. Guide `rules-and-listing`.
- `plan` says plainly that things of GTA VI do not belong into FiveM, and that characters which answer with a language model are not settled.

## What GTA V Enhanced cannot do today

- `fivemforge check <resource> --edition enhanced` names what breaks there, with the way around it. `fivemforge data enhanced-breaks` is the table: what, since when, where it is said.

## Money: `fivemforge economy`

- `economy <server>` reads pay, prices and what can be sold, also of frameworks it does not know: hours until a car, endless money, numbers that do not fit. As numbers and as a page with charts.
- `economy new my_economy.json` and `economy my_economy.json --days 180` play a design with invented players: money made and destroyed, rich and poor, who reaches which goal. Guide `economy`.

## Proof in the game: `fivemforge probe`

- `probe golden` has a sample of every kind: a prop that falls, interiors in the open, behind a wall of the game and as an instance, a car with parts and a siren, a station on the radio wheel, sound, clothes, tattoo, weapon, animation, page. It walks through doors, drives, listens, and takes a picture of each on a test server.
- `probe read --out report` makes a page with the pictures and says what failed and why.
- Every answer that writes a game file has a line `proof`: a sample of this kind worked in the game, or `not proven in the game yet`. `probe proven` lists both. The list is empty until somebody has done the run.

## Ready to sell: `package --shop`

- `fivemforge package <resource> --shop --store "Night Market" --license personal` writes the zip, README, INSTALL, SUPPORT and licence, the text of the store page, pictures of its pages and models, a cover, a short clip, a page with what was checked, and the steps that are left to you. It is read from the resource, in place of invented; gaps stand in square brackets. Nothing is uploaded. Guide `selling`.

## Ways to get the forge

- Prepared, not published: one wheel with everything inside (`uvx fivem-forge`, `pipx install fivem-forge`), an entry for the MCP registry, and a workflow that publishes only when the owner starts it by hand. Steps: `docs/RELEASE.md`.

## The front page

- A new README: one minute from a wish to a zip, an honest table of other tools, what is proven and what is not. `docs/GALLERY.md` has 24 things with the commands that made them; their sources lie in `docs/gallery/sources`. Pictures with furniture of the game are gone.

Not seen in a running game yet: the golden samples themselves, their pictures, and every measurement of the probe.
