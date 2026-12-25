# {{title}}

From the loading screen into the world: choose or create a character, dress it, pick a place, play. Everybody does this alone, in a routing bucket of their own.

<!--@if framework=standalone-->
Characters are kept in the table `{{ident}}_people`, which makes itself. Needs ox_lib and oxmysql. For a server without a framework; beside ESX, QBCore, Qbox, ox_core, ND_Core or `basic-gamemode` it stays off and says so in the console.

A character here is a name, a date of birth, a body, a look and a place. Money, jobs and vehicles are not part of it: `fivemforge new framework` makes a core that has them, with a selection of its own.
<!--@end-->
<!--@if framework=qbcore-->
Takes the place of qb-multicharacter and qb-spawn. qb-core still loads, saves and deletes the characters, so other scripts notice nothing. Needs ox_lib, oxmysql and qb-core.

Keep qb-multicharacter when the server uses qb-houses or qb-apartments: it hands those two their data while a player joins, and qb-spawn brings people back into their home. This resource does neither.
<!--@end-->
<!--@if framework=qbox-->
Takes the place of the selection inside qbx_core. qbx_core still lists, makes, loads and deletes the characters, so other scripts notice nothing. Needs ox_lib, oxmysql and qbx_core.

Keep the built-in selection when new characters are to choose a start apartment: that choice belongs to it.
<!--@end-->

## Set up

<!--@if framework=standalone-->
1. In `server.cfg`, after `ox_lib`, `oxmysql` and `spawnmanager`: `ensure {{name}}`. Remove `basic-gamemode`.
2. Start `illenium-appearance` before this resource and new characters open its editor. Its authors document it for frameworks only: try it on your server first. Another editor needs the same two exports, `startPlayerCustomization` and `setPedAppearance`; its name goes into `Config.Editor`. Without one, everybody wears the first clothes of the game.
3. The automatic respawn of `spawnmanager` is off from here on, or it would pull people out of the selection. Somebody who dies now stays down until a script brings them back: `fivemforge guide characters#death` has a short one.
<!--@end-->
<!--@if framework=qbcore-->
1. Remove `qb-multicharacter` and `qb-spawn` from the `[qb]` folder. As long as qb-multicharacter runs, this resource stays off and says so in the console.
2. In `server.cfg`, after `ensure [qb]`: `ensure {{name}}`.
3. The look comes from qb-clothing or illenium-appearance, whichever runs. A new character gets the editor as soon as it stands in the world.
<!--@end-->
<!--@if framework=qbox-->
1. In `qbx_core/config/client.lua`: `useExternalCharacters = true`. Until then this resource stays off and says so in the console.
2. In `server.cfg`, after `qbx_core`: `ensure {{name}}`. Remove `qbx_spawn`.
3. The number of characters and the starter items stay in `qbx_core/config`. The look comes from illenium-appearance; a new character gets the editor as soon as it stands in the world.
<!--@end-->
4. Go through `config/server.lua` for the places and `config/shared.lua` for names, years and the stage. Walk to a new stage in the game and take its coordinates there: nobody has tested yours before you.

Texts are in `locales/`. `Config.Locale` picks the language.

## In the game

`/relog` brings a player back to the selection. It is for `group.admin`; without `Group` in `Config.Relog` everybody may use it, also to get out of a fight.

## For other scripts

<!--@if framework=standalone-->
| | |
|---|---|
| server: `exports['{{name}}']:getCharacter(src)` | `id`, `firstName`, `lastName`, `birthDate`, `gender`, or nil while the player chooses |
| server: `exports['{{name}}']:logout(src)` | back to the selection |
| server event `{{name}}:entered` | `(src, id)`: the character stands in the world |
| server event `{{name}}:left` | `(src, id)`: the player left or went back to the selection |
| client event `{{name}}:client:entered` | the same moment on the client: show the HUD now |

Keep your own data by the character's `id`, never by the licence: the licence of some players changes. This resource finds their characters again by the Cfx.re account.
<!--@else-->
The usual events: `QBCore:Server:OnPlayerLoaded` and `QBCore:Client:OnPlayerLoaded` when the character stands in the world, not before. After a logout the client gets `QBCore:Client:OnPlayerUnload`.
<!--@end-->

## Tests

`fivemforge test` runs `tests/` with players who create, choose, delete, lie, click ten times and leave in the middle. `fivemforge ui` plays the page and takes pictures. Not covered: how stage, camera and the way down to the ground look in the game. Look at those with two real clients.
