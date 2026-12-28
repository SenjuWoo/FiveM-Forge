---
title: Several developers on one server
summary: Saved SFTP logins per server, syncing server-side edits and resolving conflicts before a push
group: server
keywords: several developers, multiple devs, team, shared server, same server, sync, conflict, conflicts, server changed, sftp connection, saved login, saved sftp, server connect, server sync, merge, three-way, forgot to push, edited on server, whose server, staging, prod, connections
---
Two people can upload to the same server with the forge without overwriting each other. Each developer keeps a saved SFTP login per server on their own PC, runs `server sync` before a push, and lets the forge stop or merge a file somebody else changed.

## Connect once per server

```text
fivemforge server connect user@host --base /resources --name prod --note "Bob's live server"
fivemforge server connect stage.example.net --user alice --base /srv/resources --name staging
fivemforge server connect --server . --base /resources
```

The first word is `user@host[:port]`, a host, or (with no word) the shared `sftp` block of `.fivemforge.json`. What is not given is filled in this order:

| Field | Where it comes from when not given |
|---|---|
| user | the address, the shared `sftp` block, `~/.ssh/config` for that host, then this PC's account name |
| port | the address, the shared block, `~/.ssh/config`, then 22 |
| hostname | `~/.ssh/config` `HostName` for a `Host` alias; the alias stays the target so its `IdentityFile` still applies |
| base | the shared block, else `/resources` (the output notes the assumption) |
| info | the shared block (`--info http://<address>:30120/dynamic.json`) |

`--user` changes a host the shared block names; `--note` says whose server it is; `--default` makes it the active connection. The first saved connection becomes active. Logins live in `.fivemforge/connections.json` inside the project, next to the other local state: keep `.fivemforge/` out of git, it is this PC's login and not a shared secret. `fivemforge server connections` lists them without passwords, `fivemforge server disconnect <name>` forgets one.

A team can commit the server facts once in `.fivemforge.json`, so each developer only adds their own account name:

```json
{
  "sftp": {
    "prod": {"host": "prod.example.net", "port": 2200, "base": "/resources", "info": "http://prod.example.net:30120/dynamic.json"},
    "staging": {"host": "stage.example.net", "base": "/srv/resources"}
  },
  "server_owned": ["*/calibration.json"]
}
```

`fivemforge server connect prod --user alice` then saves Alice's login under `prod`; `--server` points at the project when it is not the current folder. After a connection exists, `fivemforge server push`, `fivemforge server sync` and `fivemforge server mailbox ...` take no address and no `--base`: an explicit first word picks another saved connection (`fivemforge server push staging`), an explicit `--base`, `--port` or `--info` overrides it for that run only. The first push given `user@host` also remembers that address, so the next one needs no argument.

## Sync before you push

`fivemforge server sync` reads the files this update would send (changed since `--since`, default the `live` tag) from the server over SFTP, one read-only session, and compares them with the git baseline, your work copy and what the server holds. It writes nothing unless `--apply` is given.

| Result group | Meaning | What to do |
|---|---|---|
| `same` | server already equals your work copy | nothing |
| `local_changed` / `only_local` | your side is newer or the file is new | commit and `server push` |
| `server_changed` | only the server changed since the baseline | `--apply` writes the server copy into your work copy |
| `merged_clean` | both sides changed different parts of a text file, merged without conflict | `--apply` writes the merged file |
| `conflicts` | both changed the same part, a binary file changed, or both added a different new file | `--apply` writes 3-way markers (text) and always saves the server copy under `.fivemforge/sync-theirs/<stamp>/`; resolve, then commit |
| `missing_on_server` | git has the file at the baseline, the server does not | check `--base`; upload with push or restore it |

`--all` widens the scan from this update's files to every tracked resource file, which catches edits somebody made straight on the server outside the current work. `--since working` compares what is not committed yet against the last commit; `--since HEAD~1` or another ref moves the baseline. `--full` lists every path instead of cutting long lists.

```text
fivemforge server sync --all                 # read-only report
fivemforge server sync --apply               # write server-only changes, clean merges and conflict markers
git diff                                     # review what came in; resolve any markers
fivemforge test <resource>
git add -A && git commit -m "sync server edits"
fivemforge server push --dry-run             # then stop the server in the panel and push
```

Before `--apply` writes, the file as it was goes to `.fivemforge/sync-backup/<stamp>/`; nothing of yours is lost. A conflict file gets both sides in diff3 markers (`<<<<<<< local`, `||||||| base`, `=======`, `>>>>>>> server`) and the server's bytes in `sync-theirs`; the command exits 1 while conflicts remain. Binary conflicts are left as your file with the server copy beside them.

## When push or mailbox stops on a foreign change

`server push` and `server mailbox push` compare each file they are about to write. If the server holds bytes that are neither the old baseline nor your new commit, nothing is uploaded and the answer names them (`foreign_changes`). That is the safety net for a forgotten sync or a hand edit in the panel. Do not reach for `--force` first:

```text
fivemforge server push
# "foreign_changes": ["resources/[local]/shop/server.lua"]  → next: fivemforge server sync --apply
fivemforge server sync --apply
# resolve markers, commit, move the live tag after the test, push again
```

`server sync` merges on top of the `since` baseline, so a conflict only appears where both developers changed the same lines; separate edits combine by themselves. A file another developer uploaded after your `live` tag that you did not touch is `server_changed` and comes in cleanly. A file they deleted in the panel is `missing_on_server`.

## Limits worth knowing

- `server sync` reads only files tracked in git under resource folders (and skips `server_owned`). A brand-new resource that exists only on the server is not listed; add it to git or copy it by hand.
- Deleted and renamed files are not removed from the server by either uploader; do those in the panel, then move the `live` tag.
- `sync` never stops or reloads the game server; it only reads. Apply merges offline, run `fivemforge test`, then upload at the usual moment.
- Mailbox users keep one login per session: `fivemforge server mailbox serve prod --queue ../session` resolves the saved connection like push does. Use `server sync` when mailbox `compare` reports `foreign_changes` too.
- Rehearse the whole thing on this PC with `--test <folder>` against a copy of the remote `resources/` folder.
