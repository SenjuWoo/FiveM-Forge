---
title: Save a file and see what comes of it
summary: `fivemforge dev` watches a project, checks a changed resource, restarts it and answers with its errors; on this PC or on a server at a hoster
group: server
keywords: dev, watch, hot reload, restart on save, auto restart, live edit, try a change, errors after saving, developer loop, watcher, rented server try
---
```
fivemforge dev myserver
(change a file and save it)
fivemforge dev wait
fivemforge dev stop
```

`dev` starts what is missing (database, server, the resource `forge-live`) and goes on in the background. `dev wait` waits for the round after a save and answers with it: what was restarted, the errors of the server, and those of the game when it runs on this PC, each with file, line and the line itself.

## What a save does

| Changed | What happens |
|---|---|
| Lua, JavaScript, page files, data the manifest names | checked, then the resource restarts, and what went down with it, too |
| A script that does not compile | nothing restarts, the old version runs on, the answer names the line |
| The manifest, a new or deleted file | the server reads the resources again first |
| README, tests, `.sql` files | nothing; for `.sql` the answer names the import |
| Models, maps, sounds, clothes, `.meta` data | restarts by itself when nobody is in the game; else the answer says who has to leave or reconnect |
| `server.cfg` | nothing: the server reads it when it starts, the answer has the line for that |
| The framework, ox_lib, the database | nothing: they need a restart of the whole server. More names: `"full_restart_resources": ["core"]` in `.fivemforge.json` |

`needs` in an answer says what only a person can do. `next` is the line for it.

- `fivemforge dev once shop` restarts one resource now, for example after a change of the database.
- `fivemforge dev status` shows the last events. `.fivemforge/dev/dev.log` in the server folder has one line for each, for a person who wants to look on.
- `fivemforge dev myserver shop` watches only this resource. `--build` also builds the page of a resource (`npm run build`) when its source changes.
- Errors that come up later, by a click in the game, are events, too: `dev wait` returns them as `while it ran`.
- Folders the watching should not look into: `"ignore_dirs": ["resources/[old]"]` in `.fivemforge.json`.

## On a server at a hoster

```
fivemforge dev --host main
```

The same loop, for a project under git and a saved connection (`fivemforge host connect`). It needs the resource `forge-mailbox` on the server: `fivemforge guide hosted-server while-people-play`. A saved resource goes there over SFTP, restarts there, and its errors come back from the console there. **Players who are online see what you try.**

It is a try, no upload. `fivemforge dev stop` gives the server its own files back; your work here stays as it is. When it is good: commit it, then `fivemforge host push --live`.

- Before the first file is sent, the server's own version is kept in git and `.fivemforge/trial.json` names every file. After a crash of the PC `fivemforge dev stop` still brings all of it back.
- As long as a try is open, `host push`, `host sync` and `host rollback` refuse and name that line.
- A file that somebody changed on the server is never overwritten: `NOTHING SENT`, and the line that takes his change in.
- A login with a password: a person runs `fivemforge dev --host main --window` in a terminal, types it there and leaves the window open.
- Rehearse it without a server: `fivemforge dev --test <folder>`, a folder on this PC that plays the server.
