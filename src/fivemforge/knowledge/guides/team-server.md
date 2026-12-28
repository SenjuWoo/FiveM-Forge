---
title: Several developers on one server
summary: Saved SFTP logins per server, syncing server-side edits and resolving conflicts before a push
group: server
keywords: several developers, multiple devs, team, shared server, same server, sync, conflict, conflicts, server changed, sftp connection, saved login, saved sftp, server connect, server sync, merge, three-way, forgot to push, edited on server, whose server, staging, prod, connections, panel activity, activity feed, pterodactyl, pelican, host panel, panel api key, api credentials, fast sync, incremental sync, pruned log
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

## Fast full sync with the host panel activity feed

`server sync --all` normally lists and reads every tracked resource file over SFTP. On a Pterodactyl or Pelican panel (many rented hosts use one), the panel keeps an activity log of files changed in its file manager, over SFTP, and through its API, and serves files through its Client API. The forge reads that log first and downloads only the files touched since the last check:

1. In the panel, open **Account → API Credentials → Create API Key** and copy the **Client API key** (it usually starts `ptlc_`). The server short id is in the panel URL: `https://<panel>/server/<id>/...` (the eight-character id).
2. Save the panel details with the SFTP login once. Either pass the whole activity page URL (`/server/<id>/activity`) or the panel address and `--panel-server <id>`:

```text
fivemforge server connect prod --panel https://control.example.com/server/1a2b3c4d/activity --panel-key-prompt
fivemforge server connect prod --panel https://control.example.com --panel-server 1a2b3c4d --panel-key-env FIVEMFORGE_PANEL_KEY
```

`--panel-key-prompt` asks for the key at a hidden prompt (type it there, never in chat or a command line). `--panel-key <KEY>` also works, but the key lands in shell history. `FIVEMFORGE_PANEL_KEY` (or `PTERODACTYL_API_KEY`/`PELICAN_API_KEY`) is the environment override, and `--panel-key-env NAME` names another variable. The key is saved only in `.fivemforge/connections.json` on this PC, which sits under a `.fivemforge/.gitignore` the forge writes, and `server connect`/`server connections` never print it (`panel_key_saved` is shown instead). A team can commit the shared `panel`, `panel_server` and `panel_key_env` in `.fivemforge.json` (in the `sftp` single block or a named profile) so each developer only saves their own SFTP user. On Windows/PowerShell, add `-ExecutionPolicy Bypass` when launching a `.ps1` helper; the hidden prompt itself needs no script.

`server connect` checks the key with one cheap activity request (`per_page=1`) and returns `panel_check` (`{"ok": true, "status": 200, ...}`). If the key is missing or rejected (HTTP 401/403/404), it still saves the connection, reports `panel_check.ok: false`, lists exact setup steps in `panel_setup`, and says the slow path will be used; it never blocks. The fallback command is `fivemforge server sync --all --no-activity`.

3. Run `fivemforge server sync --all`. The first run reads every tracked file over SFTP and records a timestamp/id cursor in `.fivemforge/panel-cursor.json` (local state, never committed). Later runs ask the panel for activity since the cursor (100 entries per page; Pterodactyl returns pages oldest to newest, so the forge reads page 1 for the page count, jumps to the last page and walks back to the cursor), turn the entries into paths, and download only the matching tracked files plus your locally changed files through `GET /api/client/servers/<id>/files/download?file=/<path>` — the signed `attributes.url` is fetched without the API key, and its bytes are compared with your git baseline (the same byte comparison as the SFTP scan). When there are no changed files the forge makes no SFTP session and no file downloads at all.

Activity entry shapes handled: `server:sftp.write`/`create`/`delete` carry `properties.files` (absolute server paths); `server:file.write` carries `properties.file`; `server:file.uploaded` carries `properties.directory` plus `properties.file`; `server:file.delete`/`rename` carry `directory` plus `files` (strings or `{from, to}` objects); directory events cover every tracked file below them. Paths arrive as `/txData/<server>/resources/...` or `/resources/...`; both are normalised against the tracked resource files and the connection's `--base`. Runtime noise and untracked files are ignored because only tracked resource files are candidates.

The answer includes an `activity` object:

```json
{"used": true, "mode": "incremental", "panel": "https://control.example.com", "server": "1a2b3c4d",
 "tracked": 1650, "fetched": 14, "pages": 1, "entries": 47, "paths": 63, "source": "panel",
 "cursor": "2026-12-28T16:20:00+00:00"}
```

`activity.fetched` is the number of files actually read (over the panel API, or SFTP for a local `--test` folder), `tracked` the tracked total, `entries`/`paths` what the activity entries named, and `source` tells you whether the bytes came from `panel` or `sftp` (`none` when nothing needed reading). On a 1,650-file server, a 47-entry window that named 63 paths produced 14 changed files in about 21 seconds, and a no-change check took about 2 seconds, against minutes for the full SFTP scan. The other groups (`same`, `server_changed`, `conflicts`, …) keep their meaning for the files compared.

The full scan is still the fallback and the periodic check:

- Every 24 hours by default (`--panel-full-hours <H>` on `server connect` or `server sync`, or `panel_full_hours` in the connection/shared block; `0` turns the periodic check off), `server sync --all` reads every file again and then uses the activity feed from there.
- `fivemforge server sync --all --no-activity` forces a full read now.
- A missing key, HTTP 401/403/404 (key lacks activity read permission or the server id is wrong), panel rate limit, network error, or a pruned/cleared activity log falls back to reading every file, reports why under `activity.fallback`, adds setup steps in `activity.setup` for key/auth failures, and never fails the sync. If downloading through the panel fails, the forge falls back to SFTP for that read and reports `activity.file_fallback`; sync still only reads. Nothing is written without `--apply`.
- Events not recorded by the panel (direct disk edits, scripts writing inside the container, a hoster with a different audit API) are not visible in the feed; the periodic full check and `--no-activity` catch them. For another hoster's audit API, use its equivalent if it exposes file paths; otherwise leave the panel unset and use the full scan.

Read-only `server sync --all` is the probe (`dry_run: true`; it only writes with `--apply`): run it once to see `activity` (first run full, later incremental), and use `--no-activity` when you want a full verification. `fivemforge server sync` (without `--all`) still compares exactly the files this update would send since `--since`; it does not need or query the panel feed. `--panel-server` and `--panel-id` are aliases. Probe the panel endpoints with this dry run before building on them; measure the fast and full paths before choosing one.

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
