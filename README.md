<!-- mcp-name: io.github.SenjuWoo/fivem-forge -->
<div align="center">

![A brick-walled bar at night: above the counter glows a neon sign that says FiveM Forge, make, check, ship, beside an anvil](docs/presentation/hero.jpg)

# FiveM-Forge

**Make, check, test and ship anything for FiveM, from one command.**<br>
Scripts, frameworks, interfaces, maps and MLOs, vehicles, clothing, weapons, sounds, whole servers.<br>
Built so that an AI agent never has to guess, and just as usable by hand.

[![CI](https://github.com/SenjuWoo/FiveM-Forge/actions/workflows/ci.yml/badge.svg)](https://github.com/SenjuWoo/FiveM-Forge/actions/workflows/ci.yml)
[![CodeQL](https://github.com/SenjuWoo/FiveM-Forge/actions/workflows/codeql.yml/badge.svg)](https://github.com/SenjuWoo/FiveM-Forge/actions/workflows/codeql.yml)
[![Release](https://img.shields.io/github/v/release/SenjuWoo/FiveM-Forge?color=ff4f8b)](https://github.com/SenjuWoo/FiveM-Forge/releases)
[![Python](https://img.shields.io/badge/python-3.12%2B-38c6ff)](pyproject.toml)
[![Dependencies](https://img.shields.io/badge/python%20packages%20needed-0-ffb066)](pyproject.toml)
[![License: MIT](https://img.shields.io/badge/license-MIT-ff4f8b)](LICENSE)

**[Install](#install)** · **[Tour](#a-tour-in-five-commands)** · **[What it makes](#what-it-makes)** · **[What it catches](#what-it-catches)** · **[Commands](#commands)** · **[For AI agents](#for-ai-agents)** · **[Changelog](CHANGELOG.md)**

</div>

> The bar above is an MLO this forge built from one JSON file: rooms, stairs, collision, lights, the neon sign. The picture was rendered from the finished game files, not taken in the game.

## Why

FiveM changed a lot in 2026, and most of what people and language models remember about it is out of date. Scripts call natives that do not exist, trust amounts sent by the client, and only fail once forty players are on the server.

The forge answers from checked data, starts your resource **without the game**, sends simulated players at it, and says plainly what it could not prove.

| | |
|---|---|
| **7,400+** natives, client and server | with signature, side, traps and an example |
| **100+** guides | short, current, with the mistakes everybody makes |
| **50+** commands | one JSON answer each, with the next command in it |
| **30+** templates, **60+** building blocks | every one passes its own tests |
| **5** frameworks | ESX, QBCore, Qbox, ox_core and ND_Core, read from their own source |
| **2** editions | FiveM for GTA V Legacy and for GTA V Enhanced |

## A tour in five commands

![Two terminals. Left: fivemforge plan turns 'a shop where players buy items, for qbox' into steps, and fivemforge new shop writes the resource. Right: check finds 0 errors, test passes 8 of 8 with the qbox framework, package writes tuner-1.0.0.zip](docs/presentation/screenshot-loop.png)

```
fivemforge plan "a shop where players buy items, for qbox"
fivemforge new shop tuner --set framework=qbox
fivemforge check tuner
fivemforge test tuner
fivemforge package tuner
```

`plan` takes any wish in plain words and answers with the commands, the guide to read and the traps.

Is there a server already? Begin with `fivemforge survey <server folder>`. It finds the core of a framework it has never seen, its player object, tables, settings, start order and clashes, and can write that down as a map for the next person or agent.

## What it makes

### Interiors and maps

![Six pictures of one interior: the lounge with a lit bar and the neon sign, a floor plan from above, the stairs at the entrance, a green office with a desk, and the landing with a railing](docs/presentation/interior.jpg)

Rooms, openings, stairs, materials, furniture, lamps and doors stand in one JSON file. The forge writes the YTYP, YMAP, YDR and YBN, reads them back, and draws every room and storey. `map edit` changes interiors you already have, also bought ones: furniture, doors, light, entity sets, new openings and whole rooms. Props are placed and clashing maps merged the same way.

```
fivemforge new mlo my_bar
fivemforge map mlo my_bar/interior.json --out my_bar --force
fivemforge map view my_bar --out pictures
```

### Vehicles

![The same generated police car twice on a wet street at night, once with a blue police livery and once with a green sheriff livery, both with the light bar on](docs/presentation/vehicles.jpg)

A mesh becomes a car with doors, seats, wheels, breakable glass, collision and five levels of detail. Handling, tuning parts, liveries, sirens and packs of many cars have commands of their own. This one came out of the generator, painted with two liveries.

### Interfaces

![Four interface templates: a loading screen with a motorway at night, a driving HUD with speed and map, a shop window with a basket, and a player list](docs/presentation/interfaces.jpg)

`ui` opens a page the way FiveM does, plays it through at four screen sizes, checks contrast, keyboard focus and running cost, and takes the pictures. These four are templates, straight from `new`.

### Clothing, weapons, sounds and the rest

![Above: a contact sheet of the police car with open doors, its bones, its collision and its levels of detail. Below: a black hoodie from the front, side and back, with raised arms and in mid-step](docs/presentation/proof.jpg)

Every asset command ends with a picture and a list of what survived the way into the game's format. Clothing is shown on the moving body, vehicles with collision and every level of detail. There are commands for weapons, native sounds, add-on peds, tattoos, particles, traffic and the pause map too. Characters can be made as well: `ped from` turns one textured body mesh into an add-on ped, `ped head` makes a custom freemode head or face texture, and `ped compose` assembles a look from collection-local pieces, draws it and can bake it into a ped.

### Sounds and animations for roleplay

```
fivemforge audio make handcuffs door-knock heartbeat --out wav
fivemforge audio say "Hands up! (gasps) Not another step." --voice "a deep male voice" --out wav
fivemforge audio car sultan
fivemforge audio engine ./v8 --out resources/v8_sound --like sultan
fivemforge new radio car_radio
fivemforge new podcast talk_show
fivemforge anim make handshake --dict me@emotes_01 --out my_emotes
fivemforge anim timing "anim@mp_player_intcelebrationmale@slow_clap:slow_clap"
fivemforge new roleplay-scene my_scenes
```

Sounds come from the models on your own computer when [AssetForge](https://github.com/SenjuWoo/AssetForge) is there, so any words work, and voices too. Without it a built-in synthesizer makes the 143 ready ones. `audio engine` builds a car's engine sound from steady loops, with optional turbo or supercharger, induction and gearbox loops, and one-shot blow-off valve, exhaust pops, startup and shutdown; `audio car` shows what a game car's sound is made of. `new radio` plays stations in vehicles and at places for everyone near; `new podcast` is a player for shows and episodes that resumes where each listener stopped. Animations are written from poses in words, or made from clips of the game. The forge finds the moment a foot lands or hands meet, so the sound plays in step for everyone near.

## What it catches

![Left: a server event that pays out whatever amount the client sends, and a client script with a native that does not exist. Right: fivemforge check names both with file and line, says that any player can send the event at any time, and gives a fix for each](docs/presentation/screenshot-check.png)

- **`check`** finds what will not work or can be abused: open rewards, prices from the client, wrong natives, missing files, duplicate ids, oversized textures, stale APIs.
- **`surface`** lists every way a client gets into a resource, what it reaches and which checks stand there. `--spec` writes the test that tries the holes.
- **`audit`** searches downloaded resources for backdoors, droppers and hidden loaders.
- **`test`** and **`boot`** run a resource in FiveM's own Lua VM and scheduler, with simulated players, network events, state bags, a database and the genuine framework sources. Specs send hostile input, disconnect players mid-purchase and look at what is left in the database.
- **`real`** starts server scripts, also JavaScript and C#, in the genuine FXServer without a licence key.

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
| `plan` a wish into steps | `new` from a template | `map` maps, MLOs, props | `survey` an unknown server |
| `native` signatures and traps | `recipe` tested parts | `vehicle` cars and handling | `server` create, start, update, back up |
| `api` framework calls | `check` what breaks | `clothing` build and fit | `add` jobs, items, shops |
| `data` models, ids, flags | `surface` what clients reach | `weapon` make and tune | `migrate` database steps |
| `guide` how it is done today | `test` with players | `audio` make, speak, pack | `db` a local MariaDB |
| `explain` an error | `boot` a whole server offline | `anim` make, time, convert | `live` drive a running server, place props |
| `search` everything at once | `ui` play and photograph pages | `asset`, `texture` any game file | `profile` what costs time |
| `vanilla` your installed game | `port` to another framework | `ped`, `tattoo`, `particle` | `convert-props` saved vehicles |
| `sync` newer data | `audit` foreign code | `population`, `minimap` | `txrecipe` txAdmin recipes |
| `capabilities` every option | `real` in the genuine server | `probe` prove it in the game | `package` ship it |

And for the forge itself: `doctor`, `setup`, `config`; for your code: `format`, `editor`.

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
- What was not proven is said, so nobody reports it as done.

## What it does not do

- It does not start the game. What only a client can show is reported as not tested; `live` connects to your own test server for that.
- It does not contain game files or keys, and it does not get around the platform's licence check. Your server key stays in your server's own `secrets.cfg`.
- The simulator with players runs Lua. JavaScript and C# are built, type-checked and started on the genuine server with `real`, but without players.
- It covers FiveM. RedM resources are recognised and left alone.

## Credits

The forge stands on work by the Cfx.re team, dexyfex (CodeWalker), the Sollumz team, the Overextended, ESX, QBCore and Qbox projects, and others. [`THIRD-PARTY.md`](THIRD-PARTY.md) lists what is bundled, what is downloaded at setup and under which terms.

The pictures show files made with the forge and rendered in Blender or a browser. Furniture in the bar is GTA V's own, drawn from an installed game. FiveM-Forge is [MIT licensed](LICENSE) and not affiliated with Rockstar Games, Take-Two or Cfx.re.
