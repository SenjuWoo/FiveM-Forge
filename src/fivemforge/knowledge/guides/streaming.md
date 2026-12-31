---
title: Streaming: stream folder, limits, conflicts, reloading
summary: Which copy of a file wins, sizes and counts, manifest lines, what a restart reloads, log messages
group: assets
keywords: stream, streaming, stream folder, asset size, 16 mb, oversized assets, pgRawStreamer, 65535, texture loss, city not loading, blurry, duplicate, conflict, data_file, DLC_ITYP_REQUEST, restart, ensure, hot reload, reconnect, cache, assetscount, increase_pool_size
---
`fivemforge check <server folder>` tests everything on this page over all resources: names, types, sizes, editions, textures, manifest lines.

## How it works

- Every file below `stream/` is offered to every player, also in subfolders. Folders are only for you: the client knows a file by **name and extension**. Names that start with a dot are skipped.
- The manifest needs no line for `stream/` itself. Some files need one to be used, see below.
- `^` in a name becomes a folder: `mp_m_freemode_01^jbib_000_u.ydd` lies in `mp_m_freemode_01/`.
- A file with the name of a game file replaces it.
- FiveM for GTAV Enhanced loads `stream_enhanced/` instead, when there is one: `guide enhanced-assets`.

## Two files with one name

Only one of them is used, for everybody or not:

- Players who join get the copy of the resource whose name is **last by bytes** (`A-Z`, then `_`, then `a-z`).
- When one of the resources is restarted, players who are online switch to that one. So two players can see different things.
- In one resource the first file found is kept.

Rename one with a prefix of its own (`abc_door.ydr`), inside the file and in the ytyp or metas too. For two resources that change the same map of the game: `fivemforge map merge`. `fivemforge check` finds all of them (`STREAM-DUPLICATE`, `MAP-CONFLICT`).

## Size and number

| Limit | What happens |
|---|---|
| 16 MiB memory for textures or geometry of one file | the server prints a warning; also at 32, 48 and 64 |
| 48 MiB | the text now says that it leads to models and textures that do not load |
| 65,535 `.ytd`, and 65,535 other files, the game's included | `pgRawStreamer ... full`: clients crash |

Memory is counted, not the size on disk. `asset info <resource>` shows it.

What the game itself uses (MiB, half of the files / nine of ten): prop model 0.2 / 1.4, prop textures 0.3 / 2.3, clothing model 0.4 / 0.7, clothing texture 0.3 / 0.5, weapon model 0.1 / 0.5, vehicle 8.6 / 15.6 with all files, whole interior 31 / 114.

Blurred textures and missing buildings in the city are the sum of all resources. Start with the largest files of `fivemforge check <server>`; `asset optimize` shrinks textures.

## Manifest lines

```lua
files { 'data/handling.meta', 'data/vehicles.meta' }

data_file 'DLC_ITYP_REQUEST' 'stream/abc_props.ytyp'      -- new models; the only file in stream/ that needs a line
this_is_a_map 'yes'                                       -- for .ymap and .ybn with new names
data_file 'HANDLING_FILE' 'data/handling.meta'            -- metas are no stream files: files {} plus data_file
data_file 'VEHICLE_METADATA_FILE' 'data/vehicles.meta'
```

`.meta`, `.xml`, `.dat`, `.awc`, `.png` in `stream/` do nothing. `fivemforge data data-files` and `guide manifest` have the types.

## After a change

`fivemforge guide reload` has the table: for what `ensure` is enough, when players leave the area first, when they reconnect. `check` names it for a resource in `after_a_change`.

When a file does not update for anybody: stop the server, delete its `cache/` folder, start again. For one player: the folder `server-cache-priv` of that client.

## What the client says

| F8 or log | Meaning |
|---|---|
| nothing | normal: a good file prints nothing |
| `it doesn't have an extension, why is this in stream/?` | a stray file |
| `it's an RPF, these don't belong in stream/` | `fivemforge asset rpf extract` |
| `no streaming module (does this file even belong in stream?)` | wrong type, see above |
| `it's a file for GTA V build 2372 or above` | raise `sv_enforceGameBuild` |
| `Could not add data_file ... invalid type` | the type is misspelt |
| `failed loading ... in data file mounter` | broken content, or the wrong type for it |
| `Fixed fwMapData contentFlags` | `fivemforge map check` names the map |
| `Physics validation failed for asset` | broken collision: build the `.ybn` again |
| `Streamer crashed on requesting ...` | that file is damaged, or escrowed at an unlucky size: `guide escrow` |
| `Archetype registration failed` | the list of models is full: `fivemforge guide debugging#blurry-or-missing-buildings` |
| `TxdStore Pool Full` | too many dictionaries: `increase_pool_size "TxdStore" 10000` in `server.cfg`, or fewer files |

F8 `assetscount` prints how full the list is.

## Large maps load slowly

A resource with many `.ymap` and `.ybn` can ship a cache (Legacy only): F8 `save_gta_cache <resource>`, copy `<resource>_cache_y.dat` from the CitizenFX data folder to the root of the resource, add it to `files {}`. On joining the log says `loading CFX_PSEUDO_CACHE`. It is tied to the name of the resource and nothing notices when it is old: make it again after every change of the map.
