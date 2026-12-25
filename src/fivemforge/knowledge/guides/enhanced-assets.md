---
title: Assets for FiveM for GTAV Enhanced
summary: Convert models and textures, what changes, what cannot be converted, what still crashes
group: assets
keywords: enhanced, gen9, gen8, convert, stream_enhanced, alchemist, asset converter, invisible on enhanced, both editions, ragekit, legacy to enhanced, upgrade assets, port assets
---
## One command

`fivemforge asset convert <resource> --to enhanced` writes `stream_enhanced/` beside `stream/`:

- `ytd ydr ydd yft ypt` are converted, everything else is copied. Enhanced loads `stream_enhanced/` **instead of** `stream/`, so a file that is missing there is missing in the game.
- A second run converts only what changed, deletes what lost its source, and leaves files alone that it did not make.
- Files it cannot convert are named with the reason, and the exit code is 1.

Then: `fivemforge check <resource> --edition both`. One file: `asset convert car.ytd --to enhanced --out <file>`. Back: `--to legacy`.

Always convert from the Legacy original. A resource with both folders runs on both editions, with the same manifest.

## What was proven

248 models of the game (props, interiors, maps, peds, vehicles, weapons, 48 with cloth) and 25 published ones were converted and read with a second, unrelated library: every vertex and triangle identical, also after the way back. No converted file has been watched in a running Enhanced client. Test each kind once with a player before you ship a pack.

## What changes inside

| Part | Change |
|---|---|
| Vertices | cloth loses its packed format; positions, normals, UVs, colours stay |
| Materials | Enhanced shaders have fixed lists of values. Those that exist on both sides are carried over, new ones get the game's default. `dropped_material_values` in the answer names what Enhanced has no place for |
| `ped_palette` clothing | the palette texture has no slot in that shader on Enhanced: recolouring by palette needs its own check there |
| Textures | same pixels. Mips below 4 pixels are cut, both editions store them differently |
| Names, bones, collision, LOD distances | unchanged |

## What cannot be converted

| Answer | Do |
|---|---|
| `escrowed` | upload the Legacy version: the Cfx portal converts it. `guide escrow#enhanced` |
| `sides that are a power of two` | `fivemforge asset optimize <resource>` first, then convert the copy |
| `Git LFS pointer`, `RDR2`, `cannot be read` | get the real file |
| `shader ... is not in the Enhanced shader table` (warning) | the material will be empty: use a shader of the game |
| `geometry would change, nothing written` | the source file is damaged or unusual; export it again |

Alchemist is the converter by Cfx. It needs a login on their portal and accepted terms, so a person has to fetch it. Two of its errors: `Texture should have at least 1 MIP` (make the texture again), `Invalid pointer` (the source is damaged).

## What still crashes or differs

- **New interiors**: an MLO placed by a resource's own `.ymap` crashes the client in every published reproduction (open: github.com/citizenfx/rfc/discussions/457). Changing or replacing an interior that the game already has works. One author reports packs that run.
- **Several add-on vehicles, peds, weapons, clothing packs**: pools are smaller. `increase_pool_size "<pool>" <extra>` in `server.cfg`; the client log names the pool: `<name> Pool Full`. The limits per pool: https://gss.cfx-services.net/v1/public/pool-size-limits/fivem_enhanced
- **File names**: `a-z 0-9 _` only, or `Asset file ... has invalid symbols in its name`.
- **`data_file` types** are matched with their case: write them in capitals.
- **Restarting a resource with assets**: let players reconnect. Nothing about hot reload is proven on Enhanced.
- The map cache (`save_gta_cache`) comes out empty in client 182 (reported, RFC 723): do not ship one for Enhanced.

## Invisible on Enhanced

1. `fivemforge check <resource> --edition enhanced`: Legacy files, or files missing in `stream_enhanced/`?
2. `fivemforge asset info stream_enhanced/<file>` beside `asset info stream/<file>`: same triangles, same size?
3. Zero triangles or a box without size: made by an old converter that lost the second vertex stream. `asset convert <resource> --to enhanced --force`.
4. Client log `fivem-for-gtav-enhanced.log`: `Failed to register raw asset`, `Invalid streaming file` name a file that is not in the Enhanced format.
