---
title: Add-on vehicles
summary: A car from a model, a single-player mod, an existing pack or nothing, as one clean resource; packs, ids, server cost, and what to do when a car does not work
group: vehicles
keywords: add-on car, addon vehicle, car pack, vehicle pack, import car, convert dlc.rpf, single player mod to fivem, vehicles.meta, spawn name, car not spawning, invisible car, merge cars, split pack, mod kit id, texture loss
---
`fivemforge vehicle new <name> [source]` writes the whole resource: model files, metas, names, manifest. What the source does not say comes from a game vehicle of the same kind (`--like`), never from guesses.

```bash
fivemforge vehicle new viper viper.glb --like sultan --label "Viper GT" --class sport --picture viper.png
fivemforge check resources/viper
fivemforge vehicle handling resources/viper --style race
```

| You have | Source |
|---|---|
| a mesh | `.glb .fbx .obj .blend`: converted, see `fivemforge guide vehicle-model` |
| finished model files | the `.yft`, or the folder with `.yft`, `_hi.yft`, `.ytd` |
| a single-player add-on | `dlc.rpf`, its folder or the `.zip`: metas, tuning parts, own engine sounds and names come along |
| an old or messy FiveM resource | its folder |
| a car of the game | its name: `vehicle new mysultan sultan` copies it out of the installed game under a new name, for the person's own server |
| only an idea | leave it out: a generated one. `--body saloon`, `coupe`, `hatch`, `suv`, `pickup`, `van`, `muscle`, `super`, `truck` |

Motorbikes, trailers and boats are made from a mesh with `--body motorbike`, `--body trailer`, `--body boat`. Helicopters, aircraft, tanks and quads are not: start from a copy of the game's own.

Afterwards: change it with `fivemforge guide vehicle-edit`, tuning parts and a workshop with `fivemforge guide vehicle-tuning`.

Options that matter: `--spawn` adds an admin command `car <model>` for testing, `--edition both` also writes `stream_enhanced/`, `--want "more grip, less top speed"`, `--top-speed 260 --zero-to-100 4.5 --drive rwd` or `--style drift` tune it at once.

The name is the spawn name, the model name and the file name at the same time. Lower case, and not a name of the game: a car in the place of a game car is `fivemforge vehicle replace`.

How it looks in the game: `fivemforge vehicle view <resource>` draws the finished files with the shade, glass and lamps of the game and names what is wrong. Tell the person what the pictures show. Nobody can prove here that a car loads and drives; that takes a game client.

## Packs

```bash
fivemforge vehicle merge resources/[cars] --name cars --out resources
fivemforge vehicle split resources/cars --out resources/[cars]
fivemforge vehicle ids resources --apply
```

One resource with 60 cars is one line in server.cfg and one place for ids; but a restart or one bad file hits all of them, so keep a pack below about 100. Merging gives clashing kit and siren ids new numbers, keeps shared sounds and names together and lists textures that several cars carry twice.

Scripts inside car resources are not merged: the answer names them. Read them first with `fivemforge audit <pack>`: a car needs no server code, and code that somebody hid in a free pack runs with all rights of the server.

Take the old resources out of server.cfg. Two resources with the same model name break both.

## Ids

| Id | Range | Shared by |
|---|---|---|
| tuning kit, `carcols.meta` `<Kits>` | 0 to 65535 on Legacy; stay below 1024 for Enhanced, nobody has tested more | all resources and the game |
| siren settings | 1 to 254, the game itself has 1 to 20 | all resources and the game |
| light settings | 1 to 254, the game itself has 208 of them, up to 217 | all resources and the game |

On a clash the last file wins: a car shows the tuning parts of another one, or a new ambulance changes the lights of every police car. `vehicle new` and `vehicle merge` look at the other resources in the same `resources` folder and take free ids. `vehicle ids resources` shows all of them.

A car without own tuning parts needs no kit and no carcols.meta: it uses `0_default_modkit` of the game.

## Cost

Memory counts per model in sight, not per car in the list: thirty different heavy cars at one meeting cause texture loss, three hundred in the list do not.

| Per vehicle, unpacked | Good | Too much |
|---|---|---|
| `.ytd` | 2 MiB | 16 MiB, the server warns |
| `.yft` | 5 MiB | 16 MiB |
| `_hi.yft` | 6 MiB | 16 MiB |
| everything | 15 MiB | 48 MiB |

Vanilla cars take 8.5 MiB in the middle. On Legacy the car's own `.ytd` is shown at 1024 at most, so 4K only costs download. `fivemforge asset check <resource>` lists the biggest files, `fivemforge guide textures` shrinks them.

## When it does not work

Run `fivemforge vehicle check <resource>` first; it finds most of this without the game.

| What people see | Cause |
|---|---|
| "model does not exist" | vehicles.meta is not loaded: missing `files` or `data_file` line, or broken XML |
| model known, never loads | file name differs from `modelName`, or the file is of the other edition |
| invisible, only a shadow | `.yft` missing, only `_hi.yft` there |
| visible near, gone at 20 m | detail levels missing, or `lodDistances` wrong |
| fine far away, broken up close | `_hi.yft` missing or from another version of the car |
| falls through the ground | no collision in the model |
| nobody can get in | the `layout` does not exist |
| drives like an Adder, or not at all | no handling entry with this `handlingId` |
| silent | `audioNameHash` is no known sound: `fivemforge guide engine-sound` |
| name is NULL or CARNOTFOUND | no text for `gameName`: `AddTextEntry` in a client script |
| grey or missing textures | `txdName` wrong, or the texture is in a parent dictionary that vehicles.meta does not name |
| no upgrades | carvariations has no entry, or names a kit that does not exist |
| works on Legacy, invisible on Enhanced | no `stream_enhanced/`: `fivemforge asset convert <resource> --to enhanced` |

## Restarting

- `handling.meta`: `ensure` the resource, spawn the car again.
- Other metas and model files: delete every spawned car of it first; a restart with one on the street can crash players. On a live server wait for the restart.
- `vehiclelayouts.meta`: players reconnect.

All file types: `fivemforge guide reload`.
