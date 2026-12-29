---
title: Several developers on one server
summary: Saved SFTP logins per server, syncing server-side edits and resolving conflicts before a push
group: server
keywords: several developers, multiple devs, team, shared server, same server, sync, conflict, conflicts, server changed, sftp connection, saved login, saved sftp, server connect, server sync, merge, three-way, forgot to push, edited on server, whose server, staging, prod, connections, panel activity, activity feed, pterodactyl, pelican, host panel, panel api key, api credentials, fast sync, incremental sync, pruned log, batch manifest, multi file push, files/write, best route, local copy authoritative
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

## Live shared-server awareness pass (do this before editing)

A live server shared with other developers or agents is not just the files on this PC: another agent may have uncommitted work, the `live` tag may not be `HEAD`, the server may be running code ahead of your copy, the panel activity feed may have changes since your cursor, and ignored `[maps]`/`[clothing]` packs and binary assets are outside normal text diffs. Run the read-only awareness pass first, even if you only plan an edit:

```text
fivemforge server sync --all --dry-run
```

Every sync answer has an `awareness` object (and the CLI warns/recommends this pass first on hosted connections):

- `git`: `head`, `branch`, `clean`, `dirty_count`, `dirty_files` — uncommitted files from other agents or your work.
- `recent_commits`: last commits (short hash, subject, date), so you know what just landed.
- `live_tag`: whether `live` exists, its commit and whether it matches `HEAD` (`matches_head`).
- `server`: `running`/`state` from a cheap panel resources probe (`running`, `offline`, `starting`, or `unknown` with a reason when there is no panel key/test rehearsal); confirm in the panel if unknown.
- `panel_activity`: activity feed mode, entries/paths, files fetched/download source, cursor/fallback — the fast sync since your last cursor.
- `untracked_packs`, `skipped_ignored`, `skipped_binary`, `untracked_binary`, `binary_compared`: ignored/untracked packs and binary files that text `git diff` skips; `skipped_ignored`/`skipped_binary` name files not compared until `--include-untracked`.
- `protocol`: the short checklist below.

Before editing: use whichever available route is best for the job (panel key, saved SFTP, direct address, or `--test`); there is no single required path. On a shared server inspect/sync the live server first and ask before overwriting or assuming — your local copy is not automatically authoritative. Then (1) inspect `git status`, recent commits and any uncommitted files from other agents, (2) compare `live` tag vs `HEAD`, (3) check whether the server is running and panel activity/fast sync since the cursor, and (4) read `STATE.md`/`PLAN.md`/owner notes. Remember live database/editor values override config files and some editors write files at runtime; include ignored/untracked packs and binary assets in comparisons (text diffs skip them); never overwrite another developer's concurrent edits. Ask before upload, restart, console or database changes. After work, report what ran, what was simulated, what is local vs live, and update the state notes.

## Fast full sync with the host panel (Client API)

`server sync --all` reads server files through the host panel's Client API or over SFTP. On a Pterodactyl or Pelican panel (many rented hosts use one), the Client API gives both the **activity log** (changed-file index) and **`files/list` + `files/download`** (full and incremental reads). A panel key alone is enough for `server connect` and `server sync --all`; no SFTP `user@host` is needed. SFTP is the fallback when the panel cannot list or read files, and is still what `server push` uses to upload.

1. In the panel, open **Account → API Credentials → Create API Key** and copy the **Client API key** (usually starts `ptlc_`). The server short id is in the panel URL: `https://<panel>/server/<id>/...` (the eight-character id).
2. Save the panel details once. Either pass the whole activity page URL (`/server/<id>/activity`) or the panel address and `--panel-server <id>`. An SFTP address is optional with a panel key:

```text
fivemforge server connect --panel https://control.example.com/server/1a2b3c4d/activity --panel-key-prompt --base /resources
fivemforge server connect prod --panel https://control.example.com/server/1a2b3c4d/activity --panel-key-prompt --base /resources
fivemforge server connect prod user@host --base /resources --panel https://control.example.com --panel-server 1a2b3c4d --panel-key-env FIVEMFORGE_PANEL_KEY
```

`--panel-key-prompt` asks for the key at a hidden prompt (type it there, never in chat or a command line). `--panel-key <KEY>` also works, but the key lands in shell history. `FIVEMFORGE_PANEL_KEY` (or `PTERODACTYL_API_KEY`/`PELICAN_API_KEY`) is the environment override, and `--panel-key-env NAME` names another variable. The key is saved only in `.fivemforge/connections.json` on this PC, which sits under a `.fivemforge/.gitignore` the forge writes, and `server connect`/`server connections` never print it (`panel_key_saved` is shown instead). A team can commit the shared `panel`, `panel_server` and `panel_key_env` in `.fivemforge.json` (in the `sftp` single block or a named profile) so each developer only saves their own key or SFTP login. On Windows/PowerShell, add `-ExecutionPolicy Bypass` when launching a `.ps1` helper; the hidden prompt itself needs no script.

`server connect` makes two cheap probes: one activity request (`per_page=1`) and one `files/list` of `/`. It returns `panel_check` (`{"ok": true, "status": 200, ...}`) and `panel_full_scan` (`{"ready": true, "method": "files/list+files/download"}` when the key can list files). If the key is missing or rejected (HTTP 401/403/404), it still saves the connection, reports `panel_check.ok: false`, lists exact setup steps in `panel_setup`, and says the slow path will be used; it never blocks. If activity works but `files/list` fails, `panel_full_scan.ready` is false with a reason and setup steps; full scans then need an SFTP target. `server connect` also reports `prerequisites` (git repo/commit/`live` tag, panel key, panel full scan, SFTP target) and `migration` steps when the git baseline is missing.

3. Run `fivemforge server sync --all`. The first run (and each periodic check) reads the server file inventory through recursive `GET /api/client/servers/<id>/files/list` and downloads candidates through `files/download` — signed `attributes.url` fetched without the API key — then records a timestamp/id cursor in `.fivemforge/panel-cursor.json` (local state, never committed). Later runs ask the panel for activity since the cursor (100 entries per page; Pterodactyl returns pages oldest to newest, so the forge reads page 1 for the page count, jumps to the last page and walks back to the cursor), turn the entries into paths, and download only the matching tracked files plus your locally changed files through the same panel download endpoint. When there are no changed files the forge makes no SFTP session and no file downloads at all. A `--test <folder>` rehearsal still reads the local folder over SFTP.

Activity entry shapes handled: `server:sftp.write`/`create`/`delete` carry `properties.files` (absolute server paths); `server:file.write` carries `properties.file`; `server:file.uploaded` carries `properties.directory` plus `properties.file`; `server:file.delete`/`rename` carry `directory` plus `files` (strings or `{from, to}` objects); directory events cover every tracked file below them. Paths arrive as `/txData/<server>/resources/...` or `/resources/...`; both are normalised against the tracked resource files and the connection's `--base`. Runtime noise is ignored; **untracked/ignored paths are not silently dropped** — they appear in `coverage` as described below.

Every `server sync` answer includes `prerequisites` and `coverage` (see the next sections). The `activity` object is added by `--all`:

```json
{"used": true, "mode": "incremental", "panel": "https://control.example.com", "server": "1a2b3c4d",
 "tracked": 1650, "fetched": 14, "pages": 1, "entries": 47, "paths": 63, "source": "panel",
 "cursor": "2026-12-28T16:20:00+00:00"}
```

`activity.fetched` is the number of files actually read (over the panel API, or SFTP for a local `--test` folder), `tracked` the tracked total, `entries`/`paths` what the activity entries named, and `source` tells you whether the bytes came from `panel` or `sftp` (`none` when nothing needed reading). On a 1,650-file server, a 47-entry window that named 63 paths produced 14 changed files in about 21 seconds, and a no-change check took about 2 seconds, against minutes for the full SFTP scan. The other groups (`same`, `server_changed`, `conflicts`, …) keep their meaning for the files compared.

The full scan is still the fallback and the periodic check, and it now runs over the panel API when the key can list files:

- Every 24 hours by default (`--panel-full-hours <H>` on `server connect` or `server sync`, or `panel_full_hours` in the connection/shared block; `0` turns the periodic check off), `server sync --all` reads every file again — recursive `files/list` plus `files/download` through the panel key, or SFTP only if the panel cannot read — and then uses the activity feed from there. `coverage.periodic_full_check` reports `hours`, `last_full_at`, `due` and why it is needed. Larger full scans download with a few parallel panel workers.
- `fivemforge server sync --all --no-activity` forces a full read now (panel files/list when the key works, else SFTP).
- A missing key, HTTP 401/403/404 (key lacks activity read permission or the server id is wrong), panel rate limit, network error, or a pruned/cleared activity log falls back to a full read, reports why under `activity.fallback`, adds setup steps in `activity.setup` for key/auth failures, and never fails the sync. If `files/list` or a `files/download` fails, the forge falls back to SFTP only when an SFTP target is saved and reports `activity.file_fallback`; with no SFTP target the answer is `ok: false` with the exact fix (save an SFTP target or fix the key's file permissions). Sync still only reads; nothing is written without `--apply`.
- Events not recorded by the panel (direct disk edits, scripts writing inside the container, a hoster with a different audit API) are not visible in the feed; the periodic full check and `--no-activity` catch them. For another hoster's audit API, use its equivalent if it exposes file paths; otherwise leave the panel unset and use the full scan.

Read-only `server sync --all` is the probe (`dry_run: true`; it only writes with `--apply`): run it once to see `activity` (first run full, later incremental), `prerequisites` and `coverage`, and use `--no-activity` when you want a full verification. `fivemforge server sync` (without `--all`) still compares exactly the files this update would send since `--since`; it does not need or query the panel feed, and downloads those files through the panel key when one is saved (SFTP when no key). `--panel-server` and `--panel-id` are aliases. Probe the panel endpoints with this dry run before building on them; measure the fast and full paths before choosing one.

## Coverage of ignored and untracked packs (maps, clothing, everything)

`server sync --all` never treats git-ignored or untracked server files as invisible. On first/periodic full scans it compares the recursive server inventory (`files/list`, a `--test` folder, or the team's panel key) with the git-tracked files; on incremental runs it compares the activity paths with tracked paths. The answer carries a `prerequisites` object and a `coverage` object:

```json
{"prerequisites": {"git_repo": true, "commit": true, "baseline_ref": true, "baseline": "a1b2c3d4e5f6",
  "panel_key": true, "panel_full_scan": true, "sftp_target": false,
  "file_sources": ["panel"], "ready": true, "missing": []},
 "coverage": {
   "inventory": "panel", "inventory_known": true, "tracked_files": 1650, "server_files": 1697,
   "untracked_packs": ["[maps]", "[clothing]"], "untracked_pack_counts": {"[maps]": 47, "[clothing]": 0},
   "server_only_count": 47, "server_only_files": ["resources/[maps]/casino/map.ymap"],
   "skipped_changes": {"count": 47, "paths": ["resources/[maps]/casino/map.ymap"]},
   "included_untracked": 0, "include_untracked": false, "complete": false,
   "warning": "47 server file(s) outside tracked candidates are not compared (packs: [maps]); ...",
   "update_archives": ["[maps]"], "next": "fivemforge server sync --all --include-untracked",
   "periodic_full_check": {"hours": 24.0, "last_full_at": "...", "due": false, "needed": "..."}}}
```

- `server_only_files` / `untracked_packs` / `untracked_pack_counts` list every server file outside git under the resource root (for example an ignored `[maps]`, `[clothing]`, `[cars]` or sound pack, a binary `.ytd`/`.ycd` never added, or a brand-new resource that exists only on the server). `skipped_changes` names the changed ones that were not compared; a top-level `warning` repeats it. A run with untracked changes but no tracked changes still returns `ok: true`, the early "no changed tracked resource files" note, and this warning.
- To compare those files too, pass `--include-untracked` or set `"include_untracked": true` in `.fivemforge.json`. On full scans the inventory's untracked files join the comparison (and, with `--apply`, new server-only files are written into the ignored folder); on incremental runs the untracked activity paths are fetched and compared. `coverage.included_untracked` counts them; binaries are compared byte-for-byte. Files still outside git stay listed under `update_archives`.
- **Keep update archives** for every folder in `coverage.update_archives` until it is tracked or included and verified. `server sync` reads and compares; it does not upload. `server push` still uploads git-tracked files over SFTP, so an ignored `[maps]`/`[clothing]` folder remains the job of its update archive unless you add it to git or use `--include-untracked` for reads.
- Ignored pack contents are outside git's three-way baseline: if your local ignored copy and the server copy differ, sync reports `conflicts` with `both_added` (server copy under `sync-theirs`; markers only for text) instead of guessing. `--apply` writes server-only untracked files into the ignored folder; review, test and keep the update archive current.
- Coverage is honest about its source: `"inventory": "panel"` (recursive `files/list`), `"test_dir"` (local rehearsal folder), `"activity"` (changed paths only, from the activity feed) or `"panel-error"` with `inventory_known: false` plus a warning when `files/list` failed and SFTP fallback could not list the tree. SFTP-only full scans without a panel key report the inventory as unknown rather than claiming complete coverage.
- AI agents: run `server sync --all --dry-run` (or `--include-untracked`) first, read `prerequisites` and `coverage`, resolve `warning` / `skipped_changes` / `conflicts`, and keep the archives for `untracked_packs` until coverage is complete. Do not tell the owner an update archive is obsolete before that.

## One-time baseline and migration from update archives

`server sync` compares against git. A folder that is not a git work copy, has no commit, or lacks the `--since` baseline tag gets an exact setup message instead of a raw git error, with `prerequisites` attached:

```text
# no repo: server sync needs a git work copy with one baseline commit
git init && git add -A && git commit -m "baseline before panel sync" && git tag live
# no commit yet: commit the first snapshot once
git add -A && git commit -m "baseline before panel sync" && git tag live
# unknown --since ref: tag the baseline once
git tag live HEAD          # or pass --since HEAD
```

One-time migration from update archives or a non-git copy:

```text
cd <server folder>
git init
git add -A
git commit -m "baseline before panel sync"
git tag live
fivemforge server connect --panel https://control.example.com/server/1a2b3c4d/activity --panel-key-prompt --base /resources
fivemforge server sync --all --dry-run              # read prerequisites + coverage; check panel_full_scan
fivemforge server sync --all --dry-run --include-untracked   # if coverage lists untracked packs you want compared
fivemforge server sync --all --apply                # optional: bring the baseline back from the server
git add -A && git commit -m "sync server baseline"  # one baseline commit before retiring archives
```

- Run a dry-run first; verify `prerequisites.ready` is true and `coverage.complete` is true or inspect every pack in `coverage.untracked_packs`; make one baseline commit and keep the `live` tag before promising any old update archive is obsolete.
- Ignored `[maps]`/`[clothing]` packs can stay on update archives until tracked or compared with `--include-untracked`; every folder listed in `coverage.update_archives` still needs its archive.
- `server connect` reports the same `prerequisites` and `migration` checklist, and `panel_setup` includes the git baseline step when the key is missing. `server sync --all --no-activity` is the full verification escape hatch after migration.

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

## One manifest for a multi-file push

A push of many files is one batch, not one push per file. `server push` and `server mailbox push` return a single `manifest` for the whole batch: `root`/`target_root`, `count`, `total_bytes`, an `id` and `sha256` covering the complete sorted batch, plus `paths` and `files` entries `{path, remote, size, sha256}`. The default answer clips the display lists to at most eight entries (`not_shown` says how many; `--full` shows every file) while `count`, `total_bytes` and `sha256` always describe all files. Read back and verify against that manifest and report one summary (`uploaded`/`verified`/`total`), not a manifest per file.

When uploading through a route that only accepts single-file writes (for example panel `files/write` called in a loop over 132 files), build one manifest first from the target root and every file's path, size and sha256, make the writes, then read back/hash every file against that manifest and report one summary. The panel activity log can still show one entry per written file; the manifest is the batch record that groups them. If a file fails verification, report that file under the one manifest and fail the batch instead of replacing the batch record.

## Limits worth knowing

- `server sync` reads resource files tracked in git under resource folders (and skips `server_owned`). Ignored or brand-new server-only files are listed in `coverage` as `server_only_files` / `untracked_packs`; use `--include-untracked` (or `"include_untracked": true`) to compare them too. A real SFTP-only full scan without a panel key cannot list the remote tree, so `coverage.inventory_known` is false with a warning; save a panel key or rehearse with `--test` for full coverage.
- Deleted and renamed files are not removed from the server by either uploader; do those in the panel, then move the `live` tag.
- `sync` never stops or reloads the game server; it only reads. Apply merges offline, run `fivemforge test`, then upload at the usual moment.
- Mailbox users keep one login per session: `fivemforge server mailbox serve prod --queue ../session` resolves the saved connection like push does. Use `server sync` when mailbox `compare` reports `foreign_changes` too.
- Rehearse the whole thing on this PC with `--test <folder>` against a copy of the remote `resources/` folder.
