<!-- mcp-name: io.github.SenjuWoo/fivem-forge -->
<div align="center">

![Eight things made with the forge: a supercar, a van with a painted livery, a record store, a loft with stairs, an inventory, a phone with games, a loading screen and a market stall](docs/presentation/hero.jpg)

# FiveM-Forge

**Say what you want for your FiveM server. The forge makes it, tries it, and says what it could not prove.**<br>
Scripts, interfaces, maps and interiors, cars, clothing, weapons, sounds, whole servers.<br>
Free. For people who do not program, and for the AI that helps them.

[![CI](https://github.com/SenjuWoo/FiveM-Forge/actions/workflows/ci.yml/badge.svg)](https://github.com/SenjuWoo/FiveM-Forge/actions/workflows/ci.yml)
[![CodeQL](https://github.com/SenjuWoo/FiveM-Forge/actions/workflows/codeql.yml/badge.svg)](https://github.com/SenjuWoo/FiveM-Forge/actions/workflows/codeql.yml)
[![Release](https://img.shields.io/github/v/release/SenjuWoo/FiveM-Forge?color=ff4f8b)](https://github.com/SenjuWoo/FiveM-Forge/releases)
[![Python](https://img.shields.io/badge/python-3.12%2B-38c6ff)](pyproject.toml)
[![Dependencies](https://img.shields.io/badge/python%20packages%20needed-0-ffb066)](pyproject.toml)
[![License: MIT](https://img.shields.io/badge/license-MIT-ff4f8b)](LICENSE)

**[One minute](#one-minute)** · **[Gallery: 24 things](docs/GALLERY.md)** · **[Install](#install)** · **[What it catches](#what-it-catches)** · **[What is proven](#what-is-proven)** · **[Compared](#compared-with-other-tools)** · **[For AI agents](#for-ai-agents)** · **[Changelog](CHANGELOG.md)**

</div>

## One minute

![Two terminals. Left: fivemforge plan turns 'a shop where players buy items, for qbox' into steps, and fivemforge new shop writes the resource. Right: check, test with the qbox framework, and package](docs/presentation/screenshot-loop.png)

```
fivemforge plan "a shop where players buy items, for qbox"
fivemforge new shop tuner --set framework=qbox
fivemforge check tuner
fivemforge test tuner
fivemforge package tuner --shop --license mit
```

Together these took 40 seconds on the PC this was written on. What you have then: a shop for Qbox, searched for mistakes, played by simulated players of whom one tries to cheat, and a zip with install steps, support text, licence, a page of what was checked, and the text for a store.

`plan` is the only command to remember. It takes any wish in plain words, in English, German or Spanish, and answers with the commands, the guide to read and the traps. When something cannot or may not be done, it says that instead.

| You say | You get |
|---|---|
| "make me a test server" | `server create my_test --framework qbox --ready`: folder, database, a job, a map, tested; you only add your licence key |
| "a van with my logo on it" | a van without needing a model, then `vehicle livery` with your picture |
| "a shop you can walk into in that building" | `map open`: a door in the wall of a building of the city and a room behind it |
| "my own radio station in the cars" | `audio radio new` with a folder of your songs |
| "are loot boxes allowed?" | the rule of the platform with its date and link, and where your server touches it |
| "how long until a player can buy a car?" | `economy`: hours for each job, endless money, prices that do not fit |

## What it makes

![A record store with wooden crates and brick walls, a loft with a kitchen and stairs, a bedroom, and the brick house from outside](docs/presentation/interiors.jpg)

**Interiors and maps.** Rooms, doors, stairs, materials and lamps stand in one small text file; the forge writes the game files, reads them back and draws every room. It opens real buildings, places props, merges clashing maps and gives rooms their sound.

![A supercar, a pickup, a van with a painted livery and a coupe with a wing, each made with one or two commands](docs/presentation/vehicles.jpg)

**Cars.** From your mesh, or without one in ten body styles: doors, seats, glass, collision, levels of detail, handling in words ("more grip, less top speed"), tuning parts for the real menu, liveries, sirens. Finished cars can be changed too.

![Four interfaces: a shop with a basket, an inventory, a phone with games, and a loading screen with a motorway at night](docs/presentation/interfaces.jpg)

**Interfaces.** Shops, inventories, menus, HUDs, phone apps, eight games, loading screens, signs for walls, each in several looks. `ui` opens a page the way FiveM does, plays it through and takes the pictures.

**And** scripts out of parts that fit together (fishing, crafting, heists, quests, a car workshop), clothing on the moving body, weapons, tattoos, animations, own peds, particles, sounds and voices, traffic, the pause map. All 24 pictures of the [gallery](docs/GALLERY.md) stand beside the commands that made them.

In numbers: **7,400+** natives with signature, side and traps; **100+** guides; **50+** commands, one JSON answer each; **30+** templates and **60+** building blocks that pass their own tests; ESX, QBCore, Qbox, ox_core and ND_Core read from their own source; FiveM for GTA V Legacy and for GTA V Enhanced.

## What it catches

![Left: a server event that pays out whatever amount the client sends, and a client script with a native that does not exist. Right: fivemforge check names both with file and line, says that any player can send the event at any time, and gives a fix for each](docs/presentation/screenshot-check.png)

- **`check`** finds what will not work or can be abused, with file, line and repair. `--edition enhanced` adds what GTA V Enhanced cannot do today, `--policy` which rules of the platform a server touches.
- **`surface`** lists every way a client gets into a script and writes the test that tries the holes. **`audit`** searches downloaded resources for backdoors.
- **`test`** and **`boot`** run scripts in FiveM's own Lua, without the game: simulated players, a database, the genuine framework sources, hostile input, players who leave in the middle of a purchase.
- **`real`** starts server scripts, also JavaScript and C#, in the genuine FXServer without a licence key.
- **`compare`** starts the old and the new version of a script and lists what the new one lost: commands, keys, events, tables, settings, and what still uses them.
- **`crash`** and **`explain`** say in words why the game or the server fell over. With a log from when it worked, `explain` shows only what is new.

## What is proven

The forge keeps three things apart:

| | |
|---|---|
| **run** | scripts, pages and databases: really executed on this PC, also with players who do not behave |
| **read back and drawn** | cars, maps, clothing, sounds: written, opened again, compared, rendered |
| **proven in the game** | only what a person and the game itself confirmed |

For the third, `fivemforge probe golden` makes one resource with a sample of every kind: interiors, a car with parts and a siren, a radio station, clothes, a tattoo, a weapon, a prop that falls, an animation, a page. Somebody runs it for about fifteen minutes; the script measures, takes pictures on a test server, and asks what only eyes and ears can judge. `fivemforge probe read --out report` makes the page of it.

**Every answer that writes a game file carries a line `proof`. Until that run is recorded for a kind, it says `not proven in the game yet`**, and `fivemforge probe proven` lists what stands. `probe make` does the same with your own files.

## Install

**Windows:** download the zip from the [latest release](https://github.com/SenjuWoo/FiveM-Forge/releases/latest), unpack it and double-click `START-HERE.bat`. It asks one question, what you want to make, and brings everything for it: Python when there is none, a compiler, .NET, Blender. Nothing has to be on the PC before and nothing is installed into Windows. Or from a shell:

```powershell
git clone https://github.com/SenjuWoo/FiveM-Forge
cd FiveM-Forge
powershell -ExecutionPolicy Bypass -File Install.ps1 -Setup
```

**Linux, macOS:** Python 3.12 or newer; the script says how to get it when it is missing. The tests run on Linux in CI. macOS is tried there as well, but nobody here has a Mac: tell us what does not work.

```bash
git clone https://github.com/SenjuWoo/FiveM-Forge
cd FiveM-Forge
sh start-here.sh
```

**Claude Code, Codex:** the repository is also a plugin. The agent then has the skill, Claude Code the command too; Python 3.12 or newer has to be there.

```
claude plugin marketplace add SenjuWoo/FiveM-Forge
claude plugin install fivem-forge@senjuwoo
```

```
codex plugin marketplace add SenjuWoo/FiveM-Forge
codex plugin add fivem-forge@senjuwoo
```

`fivemforge doctor` shows what works on your PC, `fivemforge doctor --fix` repairs what it can, `fivemforge setup --list` shows what can be added and how big it is. Tools, downloads and test servers stay in `.forge/` inside this folder. `fivemforge uninstall` (or `Uninstall.ps1`) removes the launcher, the PATH entry and the agent skill.

## Commands

`fivemforge capabilities` lists them all, `fivemforge capabilities <command>` shows the options of one.

| Look up | Code | Game files | Servers |
|---|---|---|---|
| `plan` a wish into steps | `new` from a template | `map` maps, interiors, props | `survey` an unknown server |
| `native` signatures and traps | `recipe` tested parts | `vehicle` cars, tuning, handling | `server` create, start, update, back up |
| `api` framework calls | `check` what breaks | `clothing` build and fit | `host` a rented server, with a way back |
| `data` models, ids, flags | `surface` what clients reach | `weapon` make and tune | `dev` save a file, see the result |
| `guide` how it is done today | `test` with players | `audio` sounds, voices, radio | `add` jobs, items, shops, parts |
| `explain` an error | `boot` a whole server offline | `anim` make, time, convert | `migrate` database steps, `db` |
| `search` everything at once | `ui` play and photograph pages | `asset`, `texture` any game file | `live` drive a running server |
| `vanilla` your installed game | `port` to another framework | `ped`, `tattoo`, `particle` | `economy` prices and pay |
| `sync` newer data | `audit` foreign code | `population`, `minimap` | `crash`, `profile`, `optimize` |
| `capabilities` every option | `real` in the genuine server, `compare` with an old version | `probe` prove it in the game, `preflight` test a change before it goes live | `package` ship it |

Is there a server already? Begin with `fivemforge survey <server folder>`. It finds the core of a framework it has never seen, its player object, tables, settings, start order and clashes.

## Compared with other tools

As of December 2026, from their own pages; we did not test each of them. Several work well together with the forge.

| Better at | Tool | The forge there |
|---|---|---|
| proof of a finished interior in the running game, with a photo tour | RP Builder (paid) | makes the interior; the run in the game is yours, with `probe` |
| modelling by hand, with a view you can touch | Blender with Sollumz, CodeWalker | no window at all: text in, files and pictures out. It works with the same files |
| fitting and sorting clothing packs in a window | grzyClothTool | builds, checks and merges from the command line |
| an interior inside a chosen building, with a mesh for walking peds | Polymorph (closed source) | `map open` cuts the wall and clears the occluders, without that mesh, and has not been seen in the game yet |
| everything that stands in the world of the game, as tables | muto-atlas | `vanilla` indexes your own game, with fewer layers |
| the health of a car pack at a glance | GarageKit | `vehicle check` and `vehicle ids`, as lists; `vehicle view` for the look |

What we have not found together in any other free tool: the wish, the files, simulated players with a database, a hostile player among them, the rules of the platform, both editions of FiveM, the way to the server, and an answer that names what it did not prove.

## For AI agents

The contract is [`AGENTS.md`](AGENTS.md); the installer also copies a small skill for agents that load skills. Hosts that speak MCP can register `python forge_mcp.py` (stdio) with five tools: `plan`, `capabilities`, `doctor`, `run` and `look`.

```mermaid
flowchart LR
    wish([a wish in plain words]) --> plan
    plan --> new[new · map · vehicle · clothing]
    server([an existing server]) --> survey --> plan
    new --> check
    check -- findings with fixes --> new
    check --> test[test · boot · ui]
    test -- pictures and failures --> new
    test --> package --> ship([a zip with its order of start])
```

- One JSON document on stdout, short by default, never a prompt or a window.
- Exit codes mean something: 0 ok, 1 findings, 2 a named failure with its fix, 3 a forge bug.
- Every failure carries `next`, the exact command to run.
- Natives, events, framework calls and model names come from checked tables; more than a hundred short guides say how it is done today.
- What was not proven is said, so nobody reports it as done.

## What it does not do

- It does not start the game. What only a client can show is reported as not tested; `live` connects to your own test server for that.
- It does not contain game files or keys, and it does not get around the platform's licence check or the protection of bought resources. Your server key stays in your server's own `secrets.cfg`.
- Nothing of GTA VI: the rules of the platform do not allow it in FiveM.
- The simulator with players runs Lua. JavaScript and C# are built, type-checked and started on the genuine server with `real`, but without players.
- `check --policy` is advice with a link to the text, no lawyer.
- It covers FiveM. RedM resources are recognised and left alone.

## Credits

The forge stands on work by the Cfx.re team, dexyfex (CodeWalker), the Sollumz team, the Overextended, ESX, QBCore and Qbox projects, and others. [`THIRD-PARTY.md`](THIRD-PARTY.md) lists what is bundled, what is downloaded at setup and under which terms.

The pictures show files made with the forge, rendered in Blender or a browser, not in the game. FiveM-Forge is [MIT licensed](LICENSE) and not affiliated with Rockstar Games, Take-Two or Cfx.re.
