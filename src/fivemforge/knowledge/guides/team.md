---
title: Several people on one server
summary: Take in what others changed on the server, merge it with yours, and keep old copies from bringing bugs back
group: server
keywords: team, team-server, several developers, two people, friend edits the server, multiple devs, shared server, sync, conflict, merge, three-way, old copy, bug came back, server changed, connections, staging, untracked, maps, clothing pack, update archive, include_untracked
---
One rule makes it work: before you change something, and before you upload, look at what lies on the server.

```text
fivemforge host sync --all           look; writes nothing
fivemforge host sync --all --apply   take it in; your files before are kept
git diff                             read it
git commit -am "Changes from the server"
fivemforge host push
```

`host push` refuses until the merged files are committed, so nobody's work gets lost in between.

## Before you begin

Every command in a project with a server reads what the last `host sync --all` found (not with `--test`, `--dry-run` or `--since`):

| It says | When | What to do |
|---|---|---|
| `server_first` with `run` | nobody looked yet, the look is older than 4 hours, or changes are not taken in | run it; `plan`, `next` and `survey` name it as `next`, and a new job begins with it |
| `server_first` with `do` | an `--apply` left a conflict nobody has decided | resolve and commit, or `--keep <file>` or `--accept <file>` |
| `new_on_server` | files lie only there; said for 4 hours | find out what they are; git does not know them, so they are not compared |

Only that record is read: nothing is sent and nothing is held back. Its limits:

- An editor or an AI that changes files without running `fivemforge` sees no notice. Write the rule into the `AGENTS.md` of your project, too.
- What changed in the last 4 hours after a look is seen by the next look or by `host push`.
- A file only on the server counts as changed when its size or date does; over SFTP the date is a day.
- A server that gives no list of its files twice in a row counts as looked at; new files there are not seen.

## What an upload checks by itself

It does not matter who starts it, a person or an AI, and whether they remember the rule. Before the first byte is written, `host push` reads on the server:

| It reads | Changed by somebody else |
|---|---|
| the files that go up | nothing is sent: `foreign_changes` |
| the other scripts of the same resources, of those they need and of those that need them | nothing is sent: `beside_yours`. Both work alone and break together: take them in, test, upload |
| the files that go up, once more right before writing | nothing is sent: `changed_just_now`. Somebody works on them at this moment |

Afterwards every file is read back. `others` in the answer says how many files were looked at.

- `--force` counts only for changes that an earlier answer has shown. Ask the person who made them first. What lay there is kept in git.
- `--dry-run` does not ask the server. A change far away from your files is no reason to stop: `host sync --all` shows it.
- **No program can check what goes past it.** An upload with WinSCP, FileZilla or the file manager of the panel asks nobody. Agree that everybody, and every AI, uploads with `host push`, and write it into the `AGENTS.md` of the project.
- Two people who upload different things in the same minute do not disturb each other's files, but the restart of one is felt by both: say it in your chat.

## What sync tells you

| Group | What happened | With `--apply` |
|---|---|---|
| `server_changed` | only somebody else changed it | his version comes into the project |
| `merged_clean` | you both did, in different places | both changes are in the file |
| `conflicts` | you both changed the same lines | both stand in the file between `<<<<<<<` and `>>>>>>>`; keep what is right, delete the marks |
| `old_copy` | his file was made from an older version than the last upload | his new lines come in, repaired lines stay repaired |
| `reverted` | the server holds exactly an older version of yours | yours stays, the next upload repairs it |
| `missing_on_server` | the file is gone there | yours stays |
| `local_changed`, `only_local` | you are ahead | nothing |

`old_copy` and `reverted` are the usual reason why a repaired bug comes back: somebody works in a folder from last month and uploads it. The forge finds the version his file came from in the history of git and merges from there.

- `--accept <file>` takes the version of the server, `--keep <file>` keeps yours. Both can be given several times.
- What you had before lies in `.fivemforge/sync-backup/`, the files of the server beside it.

## Give your state to others

Somebody without git gets an archive after each upload:

```text
fivemforge host pack                 what changed since the last archive, numbered
fivemforge host pack --all           the whole project
```

He unpacks it over his folder and deletes what `REMOVED.txt` names. From then on his copy is no old copy.

## Files that git does not know

Map and clothing packs are often too big for git. `host sync --all` names what lies only on the server (`coverage`). With `--include-untracked`, or `"include_untracked": true` in `.fivemforge.json`, it compares them, too. An upload never sends them: use an SFTP program for a pack, and `fivemforge check <pack>` first.

## More than one server

```text
fivemforge host connect user@host --base /resources --name test
fivemforge host connections
fivemforge host push test
```

Every server has a bookmark and a history of its own. Everybody signs in with an account of his own; what is the same for all can stand in `.fivemforge.json`, without any password: `{"sftp": {"host": "play.example.net", "port": 2022, "base": "/resources"}}`.

## Rules worth writing down

Who may restart, who decides about prices, which files belong to whom: `fivemforge project init` makes one file `FORGE.md` for it, which people and AIs read first: `fivemforge guide project-file`. Editors in the game and rows in the database win over config files; ask before you change either on a server with players.
