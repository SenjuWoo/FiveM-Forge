---
title: Work on a server that exists
summary: Change a live server safely: copy, survey, baseline, database, way back
group: server
keywords: existing server, take over, inherited, live server, old server, someone else's server, survey, baseline, git, backup, read only, information_schema, collation, 1267, illegal mix of collations, duplicate_resource, migration, rollback, batch manifest, multi-file push, files/write, best route, shared server overwrite, local copy authoritative
---
Players have money and cars in this database. Every step below exists because skipping it has cost somebody a server.

## The procedure

1. **Copy, and prove the copy.** `fivemforge server backup <server> --out <folder outside the server>` takes the files and a local database. For a database on another machine: `mariadb-dump --single-transaction --routines --triggers <db> > before.sql`. Restore it once into an empty database. A dump that was never restored is a hope, not a backup.
2. **Survey.** `fivemforge survey <server>` reads every config that `server.cfg` runs: framework, order, what is missing, what clashes, which scripts do the same job. `fivemforge audit <server> --baseline audit.json` looks for backdoors and remembers every file.
3. **Baseline in git.** First move the licence key and the database password from `server.cfg` into `secrets.cfg` (`exec secrets.cfg`), then ignore `secrets.cfg`, `cache/`, `*.log`, `txData/` and the database folder, then make the first commit. In the other order the password stays in the history.
4. **Read the database, change nothing.** Work on the restored copy, or with a user that has `SELECT` only. Queries below.
5. **Change by adding.** A new resource in a category of its own, with exports, events and hooks. When a file of the framework has to change, change data (items, jobs), not code, and give it a commit of its own.
6. **Tables through migrations.** `fivemforge recipe migrations --into <resource>`: numbered files, each runs once, and `CREATE TABLE IF NOT EXISTS` makes a second run harmless.
7. **Prove it three times.** Offline with `check`, `test` and `boot --framework <name>`; then on the copy of the server; then live, at a restart that the players know about.
8. **Know the way back** before you go live: the commit, the dump, and for each migration the statement that undoes it.

Ask the owner first: who else changes files, when a restart is possible, which scripts are paid and encrypted, and which of two scripts of a kind is the one in use.

## How the server finds resources

| Rule | What it means for you |
|---|---|
| A folder in brackets is a category, any other folder is a resource named after it | renaming a folder breaks every `exports.name` and `@name/file` |
| A folder name with spaces (`some map v1.1`) runs as `some%20map%20v1.1` | every `refresh` counts it as new and stops the running one; rename without spaces during a restart |
| Two resources with one name: the first one found runs, with the warning `exists in more than one place` | a backup copy inside `resources/` can replace the live script without a word in the game. Keep copies outside |
| `ensure [category]` stops at the first resource it cannot find | one missing dependency and the rest of the folder does not start |
| `restart [category]` does not exist | `ensure` each resource by name |
| `chat` comes with the server unless `resources_useSystemChat` is false | not in `resources/` is not missing |
| `hardcap` and `sessionmanager` are gone since August 2026 | delete their lines |

A table that stands in an `.sql` file and not in the database is not always a mistake. Some scripts create their tables at the start, and some files of the public recipes are never run. Search the code for `CREATE TABLE` first.

## Queries that change nothing

`fivemforge db query "<sql>" --server <server>` runs one on a local copy.

```sql
SELECT VERSION(), @@sql_mode, @@character_set_server;

SELECT TABLE_NAME, ENGINE, TABLE_ROWS, TABLE_COLLATION FROM information_schema.TABLES
 WHERE TABLE_SCHEMA = DATABASE() AND TABLE_TYPE = 'BASE TABLE' ORDER BY 1;

SELECT TABLE_NAME, COLUMN_NAME, COLUMN_TYPE, IS_NULLABLE, COLUMN_DEFAULT, COLUMN_KEY, COLLATION_NAME
  FROM information_schema.COLUMNS WHERE TABLE_SCHEMA = DATABASE() ORDER BY 1, ORDINAL_POSITION;
```

`TABLE_ROWS` is an estimate. Use `COUNT(*)` when the number matters.

## Two collations in one join

`ERROR 1267: Illegal mix of collations` means that two text columns sort by different rules. Fresh ESX databases on MariaDB 11.5 and newer have this from the first day: `CHARSET=utf8` without a collation takes the default of the database server, and that default changed. Find the pairs:

```sql
SELECT a.TABLE_NAME, b.TABLE_NAME, a.COLUMN_NAME, a.COLLATION_NAME, b.COLLATION_NAME
  FROM information_schema.COLUMNS a JOIN information_schema.COLUMNS b
    ON a.TABLE_SCHEMA = b.TABLE_SCHEMA AND a.COLUMN_NAME = b.COLUMN_NAME AND a.TABLE_NAME < b.TABLE_NAME
   AND a.COLLATION_NAME <> b.COLLATION_NAME
 WHERE a.TABLE_SCHEMA = DATABASE() AND a.COLUMN_NAME IN ('citizenid', 'identifier', 'owner', 'plate', 'license');
```

- In a **new table** write the collation of the column it joins with: `identifier VARCHAR(60) CHARACTER SET utf8mb3 COLLATE utf8mb3_general_ci NOT NULL`. A foreign key needs the same type and the same collation.
- In **one query** say which rule counts: `ON w.identifier = u.identifier COLLATE utf8mb3_general_ci`. An index of the other column cannot help then.
- Converting old tables (`ALTER TABLE ... CONVERT TO CHARACTER SET`) locks and rewrites them. Do it on the copy first, at a restart, and never for one half of a foreign key.

`survey` reports collations as the `.sql` files on disk write them. What the database really has, only the query tells.

One more surprise: the `install.sql` of ox_core names its own database, `overextended`. Imported by hand its tables land there and not in yours.

## Working with a non-technical owner and a live server

When an owner and an AI agent share a live server:

- **Local work copy:** keep a complete copy of `resources/` outside the server in a local git repo with no remote. Keep `server.cfg`, the database, admin lists and keys out; list files holding keys by location only (never value).
- **Clear agent rules (`AGENTS.md`):** change the copy first, test (`fivemforge test --against HEAD~1`), commit one subject per commit, then ask before each upload, restart or database change. The owner backs up files and database before the first upload of the day.
- **Protect runtime files:** put every JSON/Lua file that the server writes itself (in-game editors, calibrations, generated thumbnails) into `.fivemforge.json` `"server_owned"`, or an upload deletes staff work.
- **Shared state (`STATE.md`):** track what is live, what is only tested, and what waits on the owner. Settings, prices and ranks are the owner's call; bugs are the agent's.
- **Post-start check without a console:** compare `resources` in `/info.json` with folders containing a manifest to spot missing resources in one line, then check the console log with `fivemforge server logs --file <log>`.
- **Game test handoff:** write a short table (`do this` | `right when that`), split into solo tests and two-player tests; the owner reports only what failed. Write panel actions in exact clicks (`Stop`, `Enter`, password, wait for `DONE`, `Start`). Always separate **simulated**, **ran on a server**, and **seen in the game**.

## Upload to a rented server (SFTP and panel)

Start with `fivemforge server deploy-plan . --since live`. Use whichever route is best for the job: the mailbox for eligible live changes, `server push` with the server stopped for core or full-restart files, the panel API for cheap sync reads. See `fivemforge guide live-updates` for a read-only comparison and a single sign-in shared by several edits. When a full restart is needed, use `fivemforge server push` with the server stopped.

Save the login once: `fivemforge server connect user@host --base /resources` fills user, port and hostname from `~/.ssh/config` where it can; after that push, sync and mailbox need no address or `--base`, and several servers are picked by name (`fivemforge server push staging`). More than one developer on the server: `fivemforge guide team-server` covers saved logins, the live shared-server awareness pass (`server sync --all --dry-run` prints `awareness`: git dirty files/recent commits, `live` tag vs `HEAD`, server state, panel activity since the cursor, skipped ignored/binary packs), `server sync --apply` and merging edits made on the host. Run that pass and read `STATE.md`/`PLAN.md`/owner notes before editing a shared live server; inspect/sync the live server first, ask before overwriting or assuming, and never treat your local copy as automatically authoritative.

1. Tag the server's current state as `live` (`git tag live`). Move it forward **only after** the in-game test passes, so `--undo` stays valid.
2. Run `fivemforge server sync --all` (read-only) when others may have edited the server; `--apply` brings their changes and clean merges into your copy. On a Pterodactyl/Pelican host panel, save the Client API key once hidden with `fivemforge server connect --panel https://<panel>/server/<id>/activity --panel-key-prompt --base /resources` (no SFTP user@host is needed for sync; guide team-server) so `--all` reads the inventory and changed files through the panel API. Read `prerequisites` and `coverage` in the answer: ignored/untracked `[maps]`/`[clothing]` packs and brand-new server-only resources are listed there (`untracked_packs`, `server_only_files`, `skipped_changes`); pass `--include-untracked` or set `"include_untracked": true` in `.fivemforge.json` to compare them too, and keep update archives for `coverage.update_archives` until covered. A non-git copy gets exact `git init`/`git commit`/`git tag live` setup commands. Then `fivemforge server push --dry-run` (`--dry-run` first: read `files`, `new_files`, `blocked_server_owned` and `not_for_the_server`; `--since <ref>` when the tag is not `live`). `fivemforge server push <user>@<host> --base /resources --info http://<ip>:<port>/dynamic.json` works without a saved connection too. `--test <folder outside the project>` rehearses the whole exchange on this PC. In Git Bash write `--base //resources`: it turns `/resources` into a folder of Windows.
3. The tool waits until `/dynamic.json` stops answering (the owner clicks **Stop**), reads every file there that it would write (when one is neither the old nor the new version, somebody edited it on the server and nothing is written), uploads what is committed, reads it all back and compares the bytes. It never deletes there: when files were deleted in git it stops and names them; the owner removes them in the panel, then the tag moves on. `server push` and `server mailbox push` return one `manifest` for the whole batch (`root`, `paths`, sizes, `sha256`) and one summary; when uploading through a route that only takes single-file writes (like panel `files/write` in a loop), build one manifest first, write the files, verify every file against it, and report one summary instead of one manifest per file.
4. SFTP traps handled automatically: whole quoted paths (never `cd`), `git cat-file --batch` (never `git show` with `[category]` brackets), exact patterns for `[category]` in `get`, plain temp filenames (`put0000`), and refusal of `--test` folders inside the project. By hand in OpenSSH `sftp`, a `[category]` folder such as `resources/[maps]/my_mlo/` is read as a one-character glob: write it as `?maps?` (or escape the brackets) in `get`/`put`; local paths keep literal brackets. The command echo showing `?maps?` is normal, the `Fetching`/`Uploading` line shows the real `[maps]` path. Back up the original, upload, then get each file back and compare its sha256 before reporting success.

For hot reloads, masked console logs, read-only SQL, live convars, player inspection and staff-only client checks without opening a port, use `fivemforge server mailbox`: run `fivemforge server mailbox init --out <resources>` to create the dependency-free `forge-mailbox` resource (`add_ace resource.forge-mailbox command.refresh allow` and `ensure forge-mailbox`), then drive it with `status`, `players`, `console`, `lua`, `sql`, `convar`, `reload`, `client-lua`, `client-shot`, `push` (including `--undo`, batched SFTP reads, `.fivemforge.json` `co_dependents`, auto-rollback on error; allows streamed assets only when 0 players are online and refuses core/database/`ox_lib`/`full_restart_resources`/bridge) or `serve --queue <dir>` over one persistent SFTP login.

## Editing a live server

- **Escalate slowly:** in-game editor/command first, then a server export via `lua`, then `push` of one resource. Use a stopped server for core, database, libraries, maps, models and metas.
- **SQL is not live:** resources cache tables at start and overwrite old rows. Use the export, or reload that resource right after a SQL edit.
- **Safe deletes:** search referencing tables, back up the row locally, run `DELETE ... WHERE id = ? AND name = ? LIMIT 1`, report `affectedRows`, reload, and prove it is gone through an export.
- **Runtime co-dependents:** resources registering stashes, garages or phone apps without a manifest dependency must restart together; list them under `"co_dependents"` in `.fivemforge.json` (e.g. `{"ox_inventory": ["my_shops"]}`) so `server mailbox push` and `reload` restart them automatically.
- **Streamed assets** require an empty server for a mailbox update. Use `server push` with a stopped server for core, database, `ox_lib` and `full_restart_resources`. Both uploaders leave deletions to the operator.
- **`refresh` and spaces in folder names** matter for new files, manifest changes and streamed asset replacements. A refresh can drop running resources with spaces in their names. Wait for an empty server in that case and check `recovered` after the refresh.
- **Clothing and character creation:** before restarting a clothing, appearance or character-creation resource while players are online, check for players still creating a character (no saved look yet) and wait until they finish.
- **Players on:** ask the owner first; a yes covers only what was named.
- **Known limits:** Lua omits SQL `NULL` columns (missing key, not `null`); `screenshot-basic` / WebGL omits NUI (HUD, menus, prompts); client errors do not reach the server console.
- **One busy lock:** `server mailbox serve --queue <dir>` holds `busy.lock` so two agents cannot overwrite `request.json`.
