---
title: Finding a fault
summary: Where messages appear, reading an error, silent failures, tests without the game, crashes
group: code
keywords: debug, debugging, error, script error, F8, console, log, stack trace, nothing happens, not working, broken, crash, crash name, dump, hitch, print, txAdmin console, CitizenFX.log, worked yesterday, since the update, compare logs, blurry, low detail, missing buildings
---
Get the exact text first. `fivemforge explain "<line>"` knows the messages of the platform and takes a whole log file too. Fix the first error after the start: the later ones are often its results.

## Where messages appear

| What | Where |
|---|---|
| server scripts, manifest, start of resources | server console, live console of txAdmin, the log file of the server |
| client scripts | F8 in the game; also in the folder `logs` of `FiveM.app` |
| pages | the tools at `http://localhost:13172` while the client runs, or `nui_devtools` in F8 |
| database | server console, lines of `oxmysql` |

A `print` shows the resource and the side: `[script:shop]`. Print the values, not "here": `print(json.encode(data, { indent = true }))`. `lib.print.debug` of ox_lib prints only when `setr ox:printlevel:<resource> "debug"` is set.

## Reading an error

```
SCRIPT ERROR: @shop/server/main.lua:42: attempt to index a nil value (local 'player')
> handler (@shop/server/main.lua:42)
```

- `@shop/server/main.lua:42`: resource, file, line. The cause is often some lines above: who should have set `player`?
- The words in brackets say what was nil: `global` (name, side, file order), `local` (your variable), `field` (part of a table), `method` (a function called with `:`).
- Several lines with `>` are the way there, newest first.
- An error in an export prints twice: the real one first, then `An error occurred while calling export` at the caller.
- Line numbers that do not fit: a comment `/* */` over several lines stands above.
- An escrowed resource shows `?` instead of file and line: only its author can read more.

## Nothing happens and no error

| Look at | With |
|---|---|
| does the resource run? | `status` of txAdmin, `ensure shop` in the console, errors at its start |
| does the file run? | a `print` in line 1; `client_scripts 'a.lua'` with an s and one text is ignored |
| does the event arrive? | `fivemforge check <all resources>` finds names without a handler; print in the first line of the handler |
| was it dropped? | more than 50 events per second from one player vanish without a message |
| is there a `return` on the way? | a check that refuses should say so while you develop |
| did the thread die? | one error ends a loop for good |
| is the value old? | a state bag handler runs before the value is stored |
| two resources with one job? | `fivemforge survey <server>` lists clashes: commands, events, keys, files with one name |
| works on your PC, not on the host | upper and lower case of file names, another framework version, a missing `add_ace` line |

## Repeat it without the game

```
fivemforge boot <resource> --players 2      starts it with its dependencies, reports errors and warnings
fivemforge test <resource>                  runs tests/*_spec.lua against the real scripts
```

Write the fault down as a test before you repair it. The test plays the player:

```lua
-- tests/buy_spec.lua
describe('buying', function()
    it('takes no money for a negative count', function()
        local sim = Sim.new { players = 1 }
        local player = sim.players[1]
        player:setCoords(vec3(25.7, -1347.3, 29.5))
        player:emit('kiosk:server:buy', 'water', -5)
        sim:advance(1000)
        expect(#player:received('kiosk:client:bought')):is(0)
        expect(#sim:errors()):is(0)
    end)
end)
```

Feeling, collisions, animations and pictures need the game. On a test server `fivemforge live lua "<code>"` runs a line, `live restart <resource>` restarts and shows new errors, `live shot` takes a picture.

## Commands in F8

| Command | Shows |
|---|---|
| `resmon true` | time and memory per resource |
| `netgraph true`, `netobjviewer true` | traffic; networked entities with owner |
| `strmem true`, `strlist true` | memory of streamed assets |
| `netEventLog true` | network events as they pass |
| `con_addChannelFilter <channel> drop` | hides a noisy channel |

Most need developer mode: on Legacy the start option `+set moo 31337`, on Enhanced `sv_devMode true` on the server. Without it the console answers `Access denied for command`.

## The server stutters

`fivemforge guide performance#measure`

## The game crashes

- The three words (such as `alpha-carbon-burger`) only stand for a place in the program, not for a cause. The same words after the same action are still a good sign.
- `fivemforge crash` reads the newest dump and the log of that time and says in words what happened: `fivemforge guide crashes`. The last lines of the log before the crash name the file or native more often than the dump.
- What did the player do? Joining: a broken streamed file or meta. At one place: map, props, collisions. When a car spawns: model, `handling.meta`, too many extras or a missing texture.
- Halve it: take half of the asset resources out, try, go on with the half that crashes. `fivemforge check <resources>` first: it finds oversized and broken files without the game.
- `Pool Full` or a crash after hours: something is created and never deleted.
- Crashes of one player only: their drivers, overlays, graphics mods. Let them start with an empty plugins folder.
- The dialog `FiveM has stopped responding` is the Window Watchdog, not a crash: the main thread did not read its window messages for 45 s or more. The suffix names the usual cause: `(script deadloop)` a client script that never waits, `(DirectX query)` the GPU stuck on the last frame (bad assets or graphics mods), `(NVIDIA drivers)` a driver from 472 to 497; no suffix is usually CPU or memory load on the PC. Read the dump's SCRIPT THREAD INFO and the client log for a SCRIPT ERROR or Pool Full before blaming a resource.

## It worked before

Something changed. Find that one thing before you repair anything:

1. **Who?** One player: that PC (mods, settings, cache). Everybody: files, `server.cfg`, live settings in the database, an update.
2. **Two logs side by side.** `fivemforge explain bad.log --good good.log` lists what stands only in the bad one, what is missing now, which numbers differ, and which warnings stand in both and are not the cause. Works for server and client logs; a second `--good` takes chance out.
3. **Two versions side by side.** `fivemforge compare <resource> --old <commit or folder>` starts both and lists commands, keys, exports, events, callbacks, tables and settings that are gone. `first` is what the new files still use.
4. **Take back one change**, start again completely, try. Many changes: take back half of them, go on with the half that has the fault.
5. **Put it back once.** The fault returns: that was it. Two things changed at once prove nothing, even when the fault is gone.

## Blurry or missing buildings

Low-detail buildings that never get sharp mean the detailed model or its texture did not get in. In this order:

1. `fivemforge explain <client log>`. `Archetype registration failed`: the list of models is full, and it stays full until FiveM is started again. Extended Distance Scaling (Settings, Advanced Graphics) to 0 helps single players, but **only from the next start**: in the running game nothing changes. The proof is a new log without that line.
2. The line is not there: compare with the log of a sharp session (`--good`). Then start once without the folders `mods` and `plugins`.
3. **The line comes while somebody joins.** The list is fullest when two far parts of the map are loaded at once: one place in the city needs about 36,000 of the 65,000 places, two far ones about 50,000, and a wider view adds to both (counted from the map files, build 3889). So look what else loads in those seconds, next to the line in the log: the room of a character screen, the preview of a spawn menu, a map resource that sets up its interiors at its start. A map script waits until the player stands in the world. When its code is locked, its open config is loaded first and may put its own `CreateThread` in front, which waits and then calls the real one.
4. Several players, one place: `fivemforge check <resources>` for textures and maps that are too big, `fivemforge guide streaming`.

## Bringing it back as a lesson

When it is repaired, keep the test, and say in the changelog what players saw, not what you typed.
