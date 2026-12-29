---
title: The forge on your PC
summary: Install, bring the tools for a kind of work, repair, update, free space, remove, connect an AI assistant
group: start
keywords: install, setup, doctor, repair, update, uninstall, disk space, cache, compiler, zig, dotnet, .net sdk, blender missing, path, offline, download failed, checksum, mcp, mcp server, ai assistant, claude, codex, cursor, linux, macos, new pc
---
## Install

Windows: unpack the zip completely, double-click `START-HERE.bat`, answer one question. Linux and macOS: `sh start-here.sh`; it needs Python 3.12 or newer and says how to get it. Nothing else has to be there: Python on Windows, the C++ compiler, .NET and Blender come by themselves, into `.forge/` in the folder of the forge, not into the system, and without administrator rights.

Afterwards open a new terminal; one that was open before does not know the command. Without the command, `fivemforge.cmd` (Windows) or `./fivemforge` in the folder does the same.

macOS is only tried by the automatic tests.

## Bring the tools for a kind of work

```
fivemforge setup --list          # what each pack is for and how many megabytes are missing
fivemforge setup scripts         # test engine, frameworks, browser: scripts, jobs, shops, menus
fivemforge setup assets          # also models, maps, clothing, vehicles, sounds
fivemforge setup everything      # also a FiveM test server with a database
fivemforge setup sim             # one component
```

An assistant asks the person before a big download. Downloads are pinned to a version and compared with a checksum. One that broke off is continued by the same command. A compiler, .NET or Blender that is on the PC already is used when it is new enough; another copy is named with `fivemforge config tools.<name>=<path>`.

## Something does not work

`fivemforge doctor --fix` first: it brings what is missing, builds again what is broken, points the launcher to a folder that was moved and renews old copies of the agent skill.

| You see | Do |
|---|---|
| `fivemforge` is not recognized, command not found | open a new terminal; still so: `fivemforge.cmd install` in the folder of the forge |
| a component is not set up | the command stands in `next` of the answer |
| the checksum of a download is wrong | once more; when it stays, something between you and the source changes the file |
| no connection | what is set up works offline; `fivemforge config offline=true` stops every try |
| exit 3 | a mistake of the forge: report the text at https://github.com/SenjuWoo/FiveM-Forge/issues |

## Update

Unpack the new zip over the old folder, or `git pull`. Then `fivemforge install` and `fivemforge doctor --fix`. `.forge/` keeps your tools, settings and test servers.

## Free space, remove

`fivemforge clean` says what takes how much and deletes nothing. `clean cache --yes`, `clean tools --yes` and `clean everything --yes` delete; `setup` brings the tools back. Test servers, their databases and your settings stay.

To remove the forge: `fivemforge uninstall` takes away the launcher, its PATH entry and the agent skill. Copy test servers you want to keep out of `.forge/`, then delete the folder.

## An AI assistant uses the forge

One with a terminal (Claude Code, Codex and others) needs only `fivemforge install`: it gets the skill. Claude Code and Codex can also take the forge as a plugin, without the zip, when Python is on the PC:

```
claude plugin marketplace add SenjuWoo/FiveM-Forge
claude plugin install fivem-forge@senjuwoo
codex plugin marketplace add SenjuWoo/FiveM-Forge
codex plugin add fivem-forge@senjuwoo
```

A plugin keeps its tools in the data folder of the user (`home` in `fivemforge doctor`), so that they outlive an update; `fivemforge clean everything --yes` before removing the plugin frees the space. Take one way, not both.

One without a terminal needs the MCP server. `fivemforge doctor --full` prints the lines for its settings under `mcp`, with the right paths. Then restart the assistant.

The server has five tools: `plan`, `capabilities`, `doctor`, `run` for every command, and `look` for pictures. Findings of a check are an answer, not an error. A cancelled call stops with all it started. `python forge_mcp.py --check` tries the server without an assistant.
