# {{title}}

Most clothing scripts save a drawable number. The game counts these numbers through all clothing collections in a row, so a game update, a new pack
or a removed pack moves every number behind it, and people wake up in other clothes. This resource converts the saved numbers.

It reads what illenium-appearance, fivem-appearance, qb-clothing and skinchanger write. Tables: `config/server.lua`. Needs ox_lib and oxmysql.

## Steps

1. While the clothes are still right, as an admin in the game: `/{{command}} learn before`
2. Change the clothing packs or the game build and restart the server.
   Merged, split or rebuilt a pack with the forge? Put the table it wrote into `data/` as `remap.json`.
3. In the game again: `/{{command}} learn after`, then leave.
4. Server console: `{{command}} preview` says how many saved looks change and which pieces have no new number because their pack is gone.
5. Server console, nobody connected: `{{command}} apply`. The old texts go to the table `clothing_migrate_backup`; `{{command}} undo <run>` puts them back.
6. Numbers in config files (job uniforms) are not in the database: `{{command}} number m jbib 630` prints the new one.

After `apply` the resource knows the new numbers as "before": for the next change start at step 2.

Too late for step 1, because only the game build changed? Do step 3, then
`fivemforge clothing before data/after.json --build <the old build>` writes `data/before.json`.

Make a backup of the database first, as before every change to it.

## Tests

`fivemforge test {{name}}`
