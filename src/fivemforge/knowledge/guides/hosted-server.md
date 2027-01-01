---
title: Change a server at a hoster
summary: Upload with a rehearsal and a way back, change it while people play, take edits of others in
group: server
keywords: hosted server, rented server, hoster, upload, deploy, push, live, sftp, ftp, panel, pterodactyl, pelican, api key, rollback, undo upload, history, mailbox, hot reload, live-updates, deleted file, protected files, server_owned, co_dependents, test ok, pack, update archive
---
Git keeps the project on this PC, `fivemforge host` carries what changed to the server and remembers it. Nobody edits files on the server by hand. When somebody does, `host sync` takes it in.

## The first time

| Step | Command |
|---|---|
| 1. The project under git, without keys | `git init`, a `.gitignore` with `secrets.cfg`, `cache/`, `txData/`, and `server.cfg` when it holds a key; then `git add -A && git commit -m "What lies on the server"` |
| 2. Save the address of the server | `fivemforge host connect user@host --base /resources --info http://<address>:30120/dynamic.json` |
| 3. Compare once | `fivemforge host sync --all --apply` |

Address, user and port stand in the panel of the host under SFTP. `--base` is the folder with the resources as an SFTP program shows it: `/resources`, or `/txData/<name>.base/resources`. The password is typed by a person, when the sftp program asks; the forge never asks for it and never stores it. With an SSH key in `~/.ssh` nobody types anything.

Step 3 sets the git tag `live`. It always names what lies on the server. The forge moves it, nobody else has to.

## Upload

```text
fivemforge check <resource>          the scripts first
git add <files> && git commit -m "Shop: bread costs 5"
fivemforge preflight                 what of it was never tried, and the test for it on this PC
fivemforge host plan                 what goes up, and whether the server has to stop
fivemforge host test                 the upload and its way back, on a copy on this PC
fivemforge host push                 stop the server in the panel before
```

`host push` waits until the server is down (that needs `--info`), signs in, and reads every file it is about to write. When one is neither the last upload nor the new version, somebody changed it there: nothing is written and the answer names it. Then it plays the upload and the way back on a copy of these files on this PC, uploads, reads everything back and compares byte for byte. After that it writes down what it did and moves `live`.

- **Deleted files** are put aside, not deleted: they wait in `forge-removed/<number>/` beside the resources folder. `--leave-removed` leaves them where they are.
- **Files the server writes itself** (settings an editor in the game saves, statistics) must not be overwritten. Name them in `.fivemforge.json` at the root of the project: `{"server_owned": ["resources/shop/data/*.json"]}`.
- **Uncommitted changes** never go up. The answer lists them.
- `--test <folder>` uses a folder of this PC as the server, `--dry-run` signs in nowhere and writes nothing.

## The way back

Start the server, look at the console, try the change in the game. Then say what you saw:

```text
fivemforge host test ok              or: host test bad
fivemforge host rollback             the state before the last upload, byte for byte
fivemforge host rollback --to 12     the state after upload 12; 0 is before the first
fivemforge host history              every upload, newest first
```

A rollback is an upload, too: it looks for changes of others first and needs the server stopped. New files of that upload are put aside. The change stays in git, so the next `host push` would send it again: repair it, or take it out with `git revert`. Database rows, and what players did, come back only from a backup (`fivemforge server backup`, or the panel).

## While people play

Scripts and pages can go up without a stop, through a small resource on the server that reads jobs from files. No port is opened.

1. `fivemforge host mailbox init --out <folder>` writes it. Upload it once with the server stopped, add the two lines the answer shows to `server.cfg`, start.
2. `fivemforge host push --live` uploads, restarts only the resources that changed and what depends on them, reads the console, and puts the old files back when a resource does not start.
3. `fivemforge host mailbox status`, `console`, `players`, `lua`, `sql`, `reload <resource>` look and act without an upload; `fivemforge capabilities host mailbox` lists all.

Not this way: the core of the framework, `oxmysql`, `ox_lib`, the mailbox itself, deleted files. `host plan` says so. Maps, models and sounds only when nobody is online. A restart throws away what a resource holds in memory: started jobs, open shops, unsaved work. Wait until nobody uses it.

Resources that belong together without naming each other in the manifest: `{"co_dependents": {"inventory": ["shops"]}, "full_restart_resources": ["core"]}` in `.fivemforge.json`.

One sign-in for a whole evening: `fivemforge host mailbox serve --queue <folder outside of the project>` in a window of its own; every other command takes `--queue <folder>`. Whoever can write into that folder drives the server. A file named `stop` in it ends the session.

## The panel instead of SFTP

A key of the panel (Pterodactyl, Pelican and hosts built on them) makes `host sync --all` fast: it asks the activity log which files were written since the last time and reads only those. The upload itself needs SFTP.

```text
fivemforge host connect --panel https://<panel>/server/<id> --panel-key-prompt --base /resources
```

The key is made in the panel under Account, API Credentials, and typed at the hidden prompt. It stays in `.fivemforge/connections.json` on this PC, which git ignores. `--panel-key-env NAME` reads it from the environment. The log misses what scripts on the server write themselves, so once a day everything is read again (`--panel-full-hours`), and `--no-activity` does it now.

## When something goes wrong

| What you see | What to do |
|---|---|
| `foreign_changes` | `fivemforge host sync --apply`, look, commit, push again. `--force` writes over them; what was there stays in git under `forge/server/<name>` |
| The connection broke during an upload | `fivemforge host push` again: files that arrived are recognised. Or `fivemforge host rollback` |
| `not one of the files lies below ...` | `--base` is wrong. Look at the path in an SFTP program |
| `Permission denied` | user, port or password; many panels want `user.<server id>` as the name and port 2022 |
| The server does not start after it | `fivemforge host rollback`, start, then read the console: `fivemforge explain "<line>"` |

A host with only a page to upload to: `fivemforge host plan --out <folder>` collects exactly the changed files in their folders.
