---
title: Check, send and verify a live update
summary: Use a single SFTP login for a reviewed Git change, with a stopped-server fallback
group: server
keywords: live, SFTP, mailbox, compare, preview, queue, hot reload, deployment, rollback, online, server-owned
---
## Pick a route

From the repository root run `fivemforge server deploy-plan . --since live`. Use the commit that actually runs on the host if you have no `live` tag. Check the files and `from_commit` and `to_commit`. Uncommitted edits never go up. Preview unfinished work with `--since working`, then commit just the intended paths. Keep a current backup.

| Change | What to do |
|---|---|
| Existing Lua, JS or UI file | Prefer mailbox push. It restarts affected resources and can interrupt active work in those resources. |
| Added file or manifest change | The bridge must be allowed to refresh. Check occupancy and space-named folders. |
| Streamed map, model, audio bank or animation | Wait for zero players. The bridge refreshes even on replacements. |
| Core, database, bridge or a configured full restart | Schedule downtime and use `fivemforge server push --server . --since live --base /resources --dry-run` first. |
| Deleted or renamed file | Both uploaders leave remote files in place. Resolve removals with the operator before sending. |

Put server-written file patterns under `server_owned` in `.fivemforge.json`. List runtime consumers under `co_dependents` when a manifest cannot express them. For example `{"co_dependents":{"store":["receipts"],"receipts":["ledger"]},"full_restart_resources":["core"]}` adds both consumers of store. A cycle adds each name once. Review dynamic registrations and work in progress too.

## One sign-in

Save the login once with `fivemforge server connect user@host --base /resources` (or name a shared `sftp` profile); mailbox, push and sync then take no address or `--base`, and `--port`, `--bridge`, `--base` still override for one run. Several developers on one server: see `fivemforge guide team-server`.

For hosted servers, `fivemforge server mailbox init --out ./staging` writes the bridge locally. Install the resource and its printed configuration once through the host's normal maintenance process. For a direct comparison the bridge is optional. Authenticate in a terminal. Keep credentials out of chat and commands. Use a local queue outside the repository, accessible only to the people trusted to operate this server. Every writer to it can control the session.

```text
fivemforge server mailbox serve user@host --base /resources --server . --queue ../session
```

In a second terminal or through the MCP run tool, use the same project root and queue. Give `--port`, `--bridge` and `--base` to the serving process only. These three commands make no changes to game resources.

```text
fivemforge server mailbox status --queue ../session
fivemforge server mailbox compare --server . --since live --queue ../session
fivemforge server mailbox push --server . --since live --base /resources --dry-run
```

`compare` reads only the paths that this committed update would send. It does not check unrelated edits, deletions, live configuration, loaded code or database values. `pending` means the expected older bytes or a missing new file. `matching` means the desired bytes are already there. On a conflict, reconcile remote changes with `fivemforge server sync --apply` (guide team-server) and repeat the comparison. The push checks again. A batch can succeed only in part.

## Apply and verify

After approval, substitute the two full commit IDs from the reviewed comparison. Recheck occupancy immediately before sending. Confirm that the follow-up comparison still reports the reviewed `to_commit`. If another commit landed, review it separately.

```text
fivemforge server mailbox push --server . --queue ../session --since <from_commit> --if-head <to_commit>
fivemforge server mailbox compare --server . --queue ../session --since <from_commit>
```

Check `verified`, `reload.states` and any errors. Require all paths to match and test the feature with a client. Only then update the live tag. A login used for one direct command can replace `--queue ../session` with `user@host` immediately after the operation and `--base /resources` at the end. Place a file named `stop` in the queue directory to end the session after the current operation. Remove that file before starting another session.

## Recovery

Use the same pinned push with `--undo` to restore modified files from the old commit. Review `stays_on_the_server` for new files. A failed upload or reload triggers read-back and recovery of modified files that still contain the bytes just sent. Recovery preserves concurrent edits detected at read-back. It leaves new files in place and names them under `recovery_needed`. Check `files_restored` separately from `rolled_back`. Storage changes cannot undo database writes or game actions.

If the connection drops or the reload is unconfirmed, inspect the running state before retrying. A timeout cannot cancel an already claimed job. Look for its ID in `out` or an unresolved `.running` file in `in`. Expired queued jobs and jobs from an earlier login cannot start through the typed client. Older bridge versions rely on an extra occupancy check over SFTP. The current bridge checks again immediately before it stops resources.
