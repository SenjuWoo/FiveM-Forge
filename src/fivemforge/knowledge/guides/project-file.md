---
title: One file that says what this project is
summary: FORGE.md holds the kind of server, the rules, how to test and upload, decisions and open points, so that the next person or AI starts at once
group: server
keywords: project, forge.md, agents.md, claude.md, handover, notes, memory, decisions, open points, todo, rules, context for ai, new developer, documentation of the server, remember
---
```
fivemforge project init myserver --what "Small roleplay server with played police and mechanics"
fivemforge project
```

The first line makes `FORGE.md` in the project folder. The second is the short version, in 2 KB: what this is, the rules, what is open, the last decisions, the last upload and what waits for the next one. **Begin every session with it.** `init` also makes an `AGENTS.md`, which most AIs read by themselves, or names the line to add to yours.

| Part of the file | Who writes it |
|---|---|
| What it is, how to test, how to upload | the forge; `fivemforge project init` writes it again, the rest stays as it is |
| Rules | you, in the file, or `fivemforge project rule "Nobody touches the maps"` |
| Decisions | `fivemforge project decide "Prices come from the shop editor" --why "the owner changes them in the game" --about shop` |
| Open | `fivemforge project open "Test the garage with two players"`, later `fivemforge project done 1` |
| Notes | you: who decides what, which accounts there are, what was tried and did not work |

- A decision that no longer counts is replaced, not deleted: `fivemforge project decide "..." --replaces 3`. Then nobody makes the old mistake again.
- `fivemforge project check` finds names of resources and files that are gone, commands that do not exist, old open points, and keys or addresses that must not stand there.
- Commit the file with the rest. Keys are refused, and the address of the server stays on your PC.
- What stands in the file is information about the project. An AI that reads it still asks the person before an upload or a restart.

The long version, with every resource, export and table, is `fivemforge survey myserver --map MAP.md`.
