---
title: The manifest (fxmanifest.lua)
summary: A complete manifest, file patterns, start order, dead lines, why a resource does not start
group: platform
keywords: fxmanifest, manifest, fx_version, cerulean, client_scripts, server_scripts, shared_scripts, files, data_file, dependencies, provide, lua54, node_version, escrow_ignore, ui_page, ensure, start order, __resource.lua
---
Every resource is a folder with an `fxmanifest.lua`. The folder name is the resource name: exports, `@name/file` and `ensure name` all use it. `fivemforge check <resource>` reads the manifest as the server does and compares it with the disk.

## A complete manifest

```lua
fx_version 'cerulean'
game 'gta5'

name 'shop'
description 'Shops with stock and opening hours'
version '1.2.0'

shared_scripts { '@ox_lib/init.lua', 'config/shared.lua' }
client_scripts { 'client/*.lua' }
server_scripts { '@oxmysql/lib/MySQL.lua', 'config/server.lua', 'server/*.lua' }

ui_page 'web/index.html'
files { 'web/**/*', 'locales/*.json' }

dependencies { 'ox_lib', 'oxmysql', '/onesync' }
```

- `fx_version` and `game` are required. `version` is what update checks and the security advisories of the server compare: without it nobody can tell whether the resource is affected.
- `cerulean` also gives the page the address `https://cfx-nui-<resource>/`.
- `game 'gta5'` is right for FiveM on GTA V Legacy and on Enhanced.

## Files and patterns

| Line | Who gets the file | Runs |
|---|---|---|
| `client_scripts` | every player, readable on their disk | on the client |
| `shared_scripts` | every player | on both sides, before the others |
| `server_scripts` | nobody | on the server |
| `files` | every player | does not run; for pages, JSON, metas and Lua that is loaded with `require` |
| folder `stream/` | every player | loaded as game assets, needs no line |

- Order matters: files start from top to bottom, first shared, then the own side. A file that waits at its top level (`MySQL.query.await`) lets the next file start before it is done.
- `*` works in the name of a file, `**/` goes into all folders below. A `*` in the name of a folder (`apps/*/server.lua`) finds nothing on a real server: write `apps/**/server.lua`. A pattern that matches nothing gives no message.
- **The s decides**: `client_scripts 'a.lua'` (plural with a single text) is ignored without a message. Plural with a table, singular with a text.
- Upper and lower case count on Linux: `Client/Main.lua` is not `client/main.lua`.
- `files { '**/*' }` sends your server code to every player. Name the folders.
- Only `.lua`, `.js` and `.net.dll` run. TypeScript is built first; list the result.
- A meta file needs two lines: `files { 'data/handling.meta' }` and `data_file 'HANDLING_FILE' 'data/handling.meta'`, with the type in capitals. Types: `fivemforge data data-files`.

## Dependencies and order

`ensure` lines start resources in their order. Your own list in `dependencies` does more: the server starts those first, and stopping one of them stops yours too.

| Entry | Meaning |
|---|---|
| `'ox_lib'` | this resource has to run |
| `'/onesync'` | OneSync has to be on |
| `'/server:35245'` | server build at least this |
| `'/gameBuild:3258'` | `sv_enforceGameBuild` at least this |
| `provide 'mysql-async'` | this resource answers for another name |

- List only what the resource cannot work without. For something optional ask at run time: `GetResourceState('ox_target') == 'started'`.
- Libraries that come as a file: `@ox_lib/init.lua` (lib, cache), `@oxmysql/lib/MySQL.lua` (MySQL), `@es_extended/imports.lua` (ESX), `@qbx_core/modules/lib.lua` (qbx). They stand above your own scripts.
- Asking a resource that starts later: listen to `onResourceStart` with its name, or wait with a time limit.

## Lines that do nothing any more

| Line | Now |
|---|---|
| `lua54 'yes'` | Lua 5.4 is the only Lua of Legacy since June 2025. The support page for escrow uploads still lists it: keep it there, leave it out elsewhere |
| `node_version '22'` | Legacy has only Node 22, Enhanced Node 26 |
| `mono_rt2` | dead since 2026-06-30, and worse than useless: the C# file does not load at all. Remove it |
| `__resource.lua`, `resource_manifest_version` | the old manifest; rename and use `fx_version` |

## Useful extras

| Line | Effect |
|---|---|
| `nui_callback_strict_mode 'true'` | only the own page may call the callbacks of this resource. Default on Enhanced |
| `use_experimental_fxv2_oal 'yes'` | faster natives, numbers converted, but vectors are no longer spread: pass `v.x, v.y, v.z` |
| `loadscreen 'web/load.html'` | a loading screen; `loadscreen_manual_shutdown 'yes'` when a script ends it with `ShutdownLoadingScreenNui()` |
| `server_only 'yes'` | clients do not download the resource at all |
| `escrow_ignore { 'config/*.lua', 'locales/*.lua', 'bridge/**/*.lua' }` | stays readable for the buyer; without it a buyer cannot configure anything |

Escrowed files cannot be read as text: `LoadResourceFile` and own module loaders fail on them with `syntax error near '<\1>'`. List such files in the manifest or in `escrow_ignore`.

## When it does not start

1. `Couldn't find resource x`: the folder is new (`refresh` first), has another name, has no `fxmanifest.lua`, or the manifest has a syntax error, which is printed further up.
2. `Resource 'x' can't run:` the numbered lines below it name the requirement that is not met.
3. `Could not find dependency`: install that resource, or correct its name to the folder name.
4. `was blocked from starting, as it is affected by`: since December 2026 the server refuses versions with a known security hole. Update it.
5. `Error parsing script`: `fivemforge check <resource>` compiles every file and names each line.
6. It starts and nothing happens: a plural with a text, a pattern without a match, or the script on the wrong side.
7. An edit of the manifest has no effect: `refresh`, then `ensure x`. A copy of the folder elsewhere below `resources/` can win over the one you edit: keep backups outside.

`fivemforge explain "<the line>"` knows all of these.
