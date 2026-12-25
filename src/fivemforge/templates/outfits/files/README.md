# {{title}}

Lockers where the people of a job put on a uniform and get their own clothes back.

- The server checks job, grade and place before it hands out an outfit. When somebody loses the job or the grade, the uniform comes off.
- An outfit is stored as clothing collection and index inside it. Drawable numbers, as most menus show them, change with every clothing pack and game update; these do not.
- Needs ox_lib and ESX, QBCore, Qbox, ox_core or a core made with `fivemforge new framework`. Uses ox_target when it starts before this resource, else a text and a key.

## Set up

1. `ensure {{name}}` in server.cfg, after ox_lib and the framework.
2. Put your lockers into `config/shared.lua`.
3. Make outfits in the game: dress up in any clothing menu, then `/saveoutfit <job> <id> <grade> <label>`, for example `/saveoutfit {{job}} winter 0 Winter uniform`.
   Do it again as the other gender with the same id. The command is for `group.admin`; the result is in `data/outfits.json`.

To leave a slot of the player alone (the mask, a watch), delete its line from the outfit in that file and restart the resource.

## For other scripts

`exports['{{name}}']:reapply()` on the client puts the uniform back on after something loaded the saved skin again. It returns false when none is worn.
With illenium-appearance this happens by itself.

## Tests

`fivemforge test {{name}}`
