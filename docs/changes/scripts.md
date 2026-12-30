# Scripts

## For a user

- **A script out of parts**: `fivemforge new script harbour --with fishing,skills,dealer` makes one resource out of finished features that fit together: what fishing reports, skills count, and the dealer buys the fish. `fivemforge add daily harbour` puts one more in. What a part needs comes along, two that do the same are refused before a file is written, and the tests of all parts run together.
- **Three ready choices**: `fivemforge new heist <name>`, `new quests <name>`, `new gathering <name>`.
- **New modules**, each with a config in plain words, texts in English, German and Spanish, tests, and a page where it needs one: fishing, hunting, mining, forestry, farming, gathering of anything, crafting, skills, daily and weekly tasks, people with dialogues, missions with steps (go, drive, work, talk, fight, hold, escort, drive somebody, waves with a boss), crews, deliveries, a taxi with customers, robberies with loot spots, races with stakes and best times, homes, pets, a camera drone, a photo mode, arcade games with lists of the best, weather events, a panel for staff, a book of the economy with taxes, a scoreboard, numbers for a web page, speed cameras, a dealer whose prices move.
- **An app in the phone**: `fivemforge add phone-app <resource>` puts one page of yours into lb-phone, Quasar, yseries, gksphone or 17mov; without a phone it opens in a frame of its own.
- **Eight minigames** on one page: lockpick, wires, code, memory, timing, rhythm, safe, slide. The server starts them, checks the time and decides.
- **For your own code**: `Activity`, `Reward`, `Can`, `Cooldown`, `Work`, `Menu`, `Objective`, `Peds`, each one line to call (`fivemforge guide modules`).
- **Items**: `fivemforge add items <resource> --server <server>` puts every item of the parts into the inventory of the server and leaves those that are there.
- **What is inside**: `fivemforge recipe --in <resource>` lists the parts, what you changed and what is newer; `--upgrade` takes the new version and keeps your files; `--remove` takes a part out.
- **Parts load in the right order**, also when they come one by one: `add` puts a part below what it uses and above what uses it.
- **The framework is remembered**: a script made for Qbox gets Qbox parts later without being told. `--set framework=standalone` works for every module, and `test --framework none` runs it without one.
- **Natives by meaning**: `fivemforge native "make a car invisible"` finds natives whose name has none of these words, for some 590 wishes.
- **`api` says when it is unsure** and names the closest calls, in place of an answer about something else.
- **`plan`** leads a wish to the modules that make it, in English, German and Spanish.

## Repaired in scripts the forge makes

- A name with a hyphen (`my-shop`) works in every template: tables, events and exports.
- Two places close to each other show one key at a time without a target script.
- Two scripts never take the same routing bucket for their own copy of the world.
- Shops refill, invoices are paid once, and a player's character name is shown, never the name of the account.

## To try in the game

Places were checked against the map of the game, not walked to: they stand in `modules/<name>/config.lua`. Fights, animations and the feel of the minigames need a person.
