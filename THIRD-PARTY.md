# Third-party

FiveM-Forge itself is MIT (`LICENSE`). This file says what comes from others, under which licence, and how the forge uses it. Pins and versions are in `upstreams.json`. Licences were read at the source on 2026-12-24; "none" means the source states no licence.

## Ships inside this repository

The full licence texts are in `licenses/`, or beside the files where the table says so.

| What | From | Licence | Where |
|---|---|---|---|
| Sofia Sans, Sofia Sans Extra Condensed | lettersoup/Sofia-Sans, through Fontsource | OFL-1.1, text beside the fonts | looks `signs` and `street`, `web/kit/fonts` |
| Inter; JetBrains Mono | rsms/inter; JetBrains/JetBrainsMono, both through Fontsource | OFL-1.1, text beside the fonts | looks `glass`; `terminal` |
| Gloock, Instrument Sans | duartp/gloock, Instrument/instrument-sans | OFL-1.1, text beside the fonts | look `noir` |
| Young Serif, DM Mono, Lora (its name is reserved: the cut file is called Ledger Text) | noirblancrouge/YoungSerif, googlefonts/dm-mono, cyrealtype/Lora-Cyrillic | OFL-1.1, text beside the fonts | look `paper` |
| Pixelify Sans, Rubik | eifetx/Pixelify-Sans, googlefonts/rubik | OFL-1.1, text beside the fonts | look `arcade` |
| Tabler Icons (a selection, only the lines) | tabler/tabler-icons, Copyright (c) 2020-2026 Paweł Kuna | MIT, notice in every `web/kit/icons.js` | `ui icons`, pages of the kit |
| React, React DOM, scheduler (built page) | facebook/react | MIT, notice beside the built page | React variants of `new page` |
| Shader and vertex layout tables | Sollumz/szio, Copyright (c) 2025 Sollumz contributors | MIT | converter and Blender data |
| Structure tables of vehicle and weapon metas | alexguirre/rage-parser-dumps | MIT | `knowledge/data/*_schema.json` |
| Interior and entity set names | Bob74/bob74_ipl | MIT | `knowledge/data` |
| How the occlusion of interiors names its files, rooms and paths | snakewiz/gtav-audio-occlusion, Copyright (c) 2021 snakewiz | MIT | `audio/occlusion.py` |
| Backdoor indicators | ImJer/blum-panel-fivem-backdoor-analysis | MIT | `knowledge/audit.json` |
| Backdoor indicators | zImSkillz/fivem-known-backdoors | Apache-2.0 | `knowledge/audit.json` |

Facts without foreign text or files: names, ids, sizes, limits and averages measured from an installed GTA V, and native names, parameters, convars, pool limits and advisories published by Cfx.re. The game files, the Cfx.re documentation and the native descriptions are not part of this repository; the forge fetches the documentation to the user's PC when it is asked for.

GTA V, FiveM and their file formats belong to Rockstar Games and Take-Two Interactive. This project is not connected with them.

## Fetched or built on the user's PC, never passed on

| What | Licence | Used for |
|---|---|---|
| FiveM source at the pinned commit (scheduler, JSON, deferred) | Rockstar Creator Platform licence; parts named in `code/LICENSE` LGPL-2.0 | the test engine runs these scripts unmodified |
| citizenfx/lua, glm, lua-cmsgpack | none stated; Lua and GLM carry MIT notices | test engine |
| lua-rapidjson, rapidjson | MIT | test engine |
| msgpack-c | BSL-1.0 | test engine |
| SQLite | public domain | database of the test engine |
| zig | MIT | compiler on PCs without one |
| .NET SDK | MIT; the archive for Windows also under the .NET Library License | builds the asset converter on PCs without an SDK |
| Blender | GPL-3.0-or-later | portable copy for PCs without one; separate program |
| Python for Windows (package `python` of nuget.org) | PSF-2.0 | runs the forge on PCs without Python 3.12 or newer |
| FXServer, Legacy and Enhanced | Rockstar Creator Platform licence | `server` |
| MariaDB | GPL-2.0 | `db`, optional |
| dexyfex/CodeWalker | none; the forge builds `CodeWalker.Core` locally and never passes it on | asset converter |
| SharpDX | MIT | dependency of CodeWalker |
| DirectXTex `texconv` | MIT | textures |
| Sollumz (Blender add-on) | GPL-3.0 | models, run inside Blender |
| szio (Python package) | MIT | models |
| FFmpeg (essentials build by gyan.dev) | GPL-3.0 | sound, separate program |
| StyLua | MPL-2.0 | `format`, separate program |
| Chromium, chrome-headless-shell | BSD-3-Clause and the licences in its archive | `ui` |
| ox_lib, oxmysql, ox_core | LGPL-3.0 | tests and `api` |
| cfxlua-require | MPL-2.0 | part of the ox_lib release |
| ox_target | MIT | tests and `api` |
| ox_inventory, qb-core, qb-inventory, qbx_core and further Qbox resources, ND_Core | GPL-3.0 | tests and `api` |
| esx_core | GPL-3.0 inside the single resources, none in the root | tests and `api` |
| cfx-server-data | none | basic resources of a server |
| citizenfx/natives, fivem-docs, DurtyFree/gta-v-data-dumps, alloc8or enums | none | lookups; kept in the cache only |
| overextended/fivem-lls-addon | MIT | `setup editor` |
| npm and NuGet packages named in the TypeScript, React and C# templates (esbuild, TypeScript, Vite, `@citizenfx/*`, `@types/*`, CitizenFX packages, MSTest) | MIT, Apache-2.0, ISC; the CitizenFX.FiveM packages under the terms on fivem.net | only when a person builds such a template |

A resource that contains code copied from a GPL-3.0 framework is GPL-3.0 itself. Calling exports is not copying.

## Needs a person

PyMateria, Alchemist and Catalyst have terms that a person has to accept; the forge names them and uses them when they are there. A server licence key, Tebex and the asset escrow need the owner's account.

## Read for facts, nothing copied

CodeWalker, ragekit, Menyoo, Map Editor, vMenu, me2ymap (file formats); illenium-appearance, qb-clothing, skinchanger, grzyClothTool, Durty Cloth Tool (clothing formats and limits); rpemotes-reborn, dpemotes (emote formats); qb-hud, qbx_hud (minimap values); GTA5-Handling-Meta, GTAVManualTransmission (handling); ox_doorlock, qb-shops, qb-storerobbery, qbx_storerobbery, qb-garages, qb-truckerjob, qb-vehicleshop, qbx_vehicleshop (coordinates and shapes of saved data); pma-voice, qb-multicharacter, qb-spawn and the scripts named in `knowledge/frameworks/contracts.json` (names of exports, events and fields); four vRP bases (names of functions and how their proxies answer); txAdmin (recipe actions and limits); documentation of Discord, Cfx.re and the vendors of paid scripts.
