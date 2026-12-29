# server-live: what is new for a user

## A server at a hoster: `fivemforge host`

- `host push` remembers what it did. It rehearses the upload and its way back on this PC, uploads, reads everything back, writes the upload down and moves the tag `live` itself. The next `host push` needs no preparation.
- `host rollback` brings back the state before the last upload, or `--to <n>` any earlier one, byte for byte, with files that were new or deleted. `host history` lists every upload.
- `host sync` recognises old copies. When somebody uploads a folder from last month, his new lines come in and repaired bugs stay repaired. Nothing is written without `--apply`; `--accept` and `--keep` decide for single files.
- Files deleted in the project are put aside on the server instead of being ignored.
- `host plan` says whether a change can go up while people play. `host test` rehearses it; `host test ok` and `host test bad` note what you saw in the game.
- `host pack` makes a numbered archive of the changes for a partner who works without git.
- `host push --live` changes scripts and pages of a running server and keeps the same history.
- Dry runs change nothing any more: no saved address, no bookmark, no place in the panel's log.
- The old lines `server push`, `sync`, `connect`, `connections`, `disconnect`, `mailbox` and `deploy-plan` still work and name the new one.
- `--base /resources` works in Git Bash.

## A server that is ready, and admins

- `server create myserver --framework qbox --ready` does everything but the licence key in about half a minute: folder, database with its tables, a job, a map (or what `--resource shop:myshop` names), git, the project file, and all tests with the real server program. Works with esx, qbcore, qbox and ox. A creation that breaks off leaves no half folder.
- `server admin add 1` (the number of the player) or `fivem:1234567` makes somebody an admin in the way the framework of the server asks for, at once and for good. `list` and `remove` belong to it.

## Save a file and see what comes of it: `fivemforge dev`

- `dev myserver` starts what is missing and watches in the background. Every save is checked, the resource restarts, and `dev wait` answers with its errors: file, line and the line itself. A script that does not compile restarts nothing.
- `dev --host main` does the same on a rented server as a try. `dev stop` gives the server its own files back, also after a crash of the PC. Uploads wait until the try is over.

## Place things in the game: `/forge`

- `/forge` in the chat shows what you look at and copies coordinates with one key. `/forge <model>` places a prop, a ped or a vehicle, `/forge zone <name>` a box, a ball or a point; the mouse moves it with a gizmo, the keys always work. Every step is saved, also across a restart.
- `live place apply --to config.lua --name props` writes the list between two marks of your file and touches nothing else; `--to map.json` puts it into a map.
- `live event <event> --args '[...]' --hostile` sends an event to your own server as a player, also with the values a cheater would try.

## Why it crashed: `fivemforge crash`

- Reads the newest crash of FiveM on this PC, a dump a player sent, a log, or a server folder, and says in words what happened, whether it is the player's PC or the server, and where to look first. With `--server` it names the maps where the player stood.

## The next person or AI starts at once: `fivemforge project`

- `project init` writes one `FORGE.md`: what the server is, the rules, how to test, how to upload. `project` gives it in 2 KB with what waits for an upload. `project decide`, `open`, `done` and `rule` add to it, `project check` finds what is no longer true and keys that must not stand there.
