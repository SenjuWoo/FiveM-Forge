---
title: FiveM for GTAV Enhanced
summary: What differs from Legacy in scripts, pages, assets and server; one resource for both
group: platform
keywords: enhanced, gta v enhanced, gen9, edition, legacy, port, convert, lua 5.5, loop variable, alchemist, stream_enhanced, sv_devMode, player id reuse, net 10, coreclr
runs: yes
---
There are two platforms with separate clients and servers: FiveM (for GTA V Legacy, the default everywhere in the forge) and FiveM for GTAV Enhanced, in early access since July 2026. A server runs one of them. Most Lua runs on both; this page lists what does not. State: December 2026, and it changes every few weeks: https://docs.fivem.net/docs/developers/legacy-vs-enhanced/

`fivemforge check <resource> --edition both` checks for both, `--edition enhanced` for this one alone.

## Scripts

| Topic | On Enhanced | Write for both |
|---|---|---|
| Lua | 5.5 with the same extras as CfxLua | see below |
| player ids | the id of a player who left goes to the next one at once | clean tables in `playerDropped`; after a wait ask `DoesPlayerExist(src)`; save under the character or `license` rows, never the id |
| state bags | handlers fire only while the entity exists; values replicate only when asked to | `state:set(key, value, true)` |
| OneSync | big mode only, no direct sync between clients | the server knows all players, a client only those near |
| NUI callbacks | only the own page may call them | the same on Legacy with `nui_callback_strict_mode 'true'` |
| JavaScript on the server | Node 26 | bundle for `node22`; the `yarn` and `webpack` builders are gone, ship the built file |
| C# | .NET 10 instead of Mono; the server sandbox refuses P/Invoke | two builds from shared code; prefer Lua or TypeScript for new work |
| natives | more than 50 server natives of its own, voice natives, `UnregisterCommand` | `fivemforge native <Name>` says when one is Enhanced only |
| KVP | another file format | the owner converts it with `kvdb-migrator` of citizenfx |

A client script asks with `IsGameEnhancedVersion()`:

```lua
-- client
local enhanced = IsGameEnhancedVersion()
RegisterCommand('edition', function()
    print(enhanced and 'GTA V Enhanced' or 'GTA V Legacy')
end, false)
```

## Lua 5.5

Announced by Cfx.re on 2026-12-03 (RFC 669) and read here in the server program of Enhanced build 182 (`_VERSION` is `LuaGLM 5.5`, inspected 2026-12-24). The points below ran in stock Lua 5.5.1, not in a client.

- The control variable of a `for` loop cannot be assigned: the file does not compile (`attempt to assign to const variable`). Only the first name counts, `v` in `for k, v` may change.

```lua
-- server
local names = { ' ann ', 'BEN' }
for i = 1, #names do
    local name = names[i]              -- a local of its own is fine on both
    name = name:lower():gsub('%s', '')
    print(i, name)
end
```

- `print(0.1 + 0.2)` shows 17 digits. Format numbers for players: `('%.2f'):format(x)`.
- The length of a table with holes comes out differently: use `table.pack` and `.n`, or no holes.
- `error(nil)` arrives as the text `<no error object>`.
- `global` is a reserved word according to Cfx.re (RFC 669). Plain Lua 5.5.1 still took it as a name here, so rename such variables and functions and you are right either way. `global x = 5` is a declaration there and a syntax error on Legacy.

## Pages

The browser of the Enhanced client is **Chromium 103**, on Legacy it is 144 (measured in client files of November 2026).

- Not there: `:has()`, container queries, CSS nesting, `oklch()`, the single properties `translate`, `rotate` and `scale`, `Array.prototype.toSorted`. Tailwind 4 uses several of them.
- Build with `target: 'chrome103'`. That rewrites syntax, it does not add functions.
- mp3, aac and h264 play on both, HEVC on neither.

## Assets

- `stream_enhanced/` replaces `stream/` when it exists. Ship both folders: Legacy files in `stream/`, converted ones in `stream_enhanced/`. Without it Enhanced still loads `stream/`, which is deprecated.
- Models and textures need the format of the ninth generation. Alchemist of Cfx (Windows 11, from portal.cfx.re, the person logs in and accepts the terms once) converts YDR, YTD, YFT, YPT and YDD.
- `data_file` types must be in capitals: `handling_file` is skipped.
- A new interior (MLO) in a resource ymap crashes the client in every published reproduction so far. Replacing one of the game works.
- Escrow works there since 2026-12-03 (Cfx.re, RFC 669) and needs a server build from that day or later. `fivemforge guide escrow#enhanced`.
- Pools are smaller for some asset kinds: several add-on vehicles can need `increase_pool_size`.

## Server

- Own download and own folder. `sv_devMode true` allows the developer commands; the start options `+set moo 31337` and `-cl2` do not exist.
- One `endpoint_add_tcp` and one `endpoint_add_udp`. Pure mode is always on, one game build only.
- `sv_entityLockdown full` exists only here. `sv_protectServerEntities`, `onesync_enableBeyond` and `sv_useAccurateSends` do nothing.
- Voice has natives of its own, on the server. pma-voice runs only through the old Mumble layer (`setr sv_mumble true`), which lets any client listen to any channel. `fivemforge guide voice` has the setup, `new radio-voice` a radio for both editions.
- A server script asks for the edition with `if CreateVoiceChannel then` (nil on Legacy) or `GetConvar('gamename', 'gta5') == 'gta5enhanced'`, a client script with `IsGameEnhancedVersion()`.
- Output of remote commands is not sent back: `PrintRemoteCommandLog(text)`.

## Moving a resource over

1. `fivemforge check <resource> --edition enhanced` and repair the errors.
2. Search for tables with `source` as key, for plain `state.x =` on clients, and for loops over `GetActivePlayers()` that expect everybody.
3. Build the page with `chrome103` and look at it: `fivemforge ui <resource> --edition enhanced` opens it in Chromium 103 (`fivemforge setup browser-enhanced` once).
4. Convert the assets into `stream_enhanced/`.
5. Test on an Enhanced server. The offline test engine runs Lua 5.4 rules: it proves the logic, not the edition.
