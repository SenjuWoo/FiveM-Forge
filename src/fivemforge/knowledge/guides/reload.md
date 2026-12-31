---
title: What a change needs: ensure, leave, reconnect or restart
summary: Per file type: does `ensure` do, or must players go away or reconnect
group: assets
keywords: reload, hot reload, restart, ensure, refresh, reconnect, after a change, does not update, old version, still shows the old, live server, dev loop, cache, server-cache-priv, streaming, update
---

`fivemforge check <resource>` names it for your files in `after_a_change`, and so does every command that writes game files.

FiveM for Legacy. Read in the source of the client's loader, not watched in a game; "reported" comes from forums and issues.

## The table

"Leave": delete or leave everything that uses the file, then `ensure`.

| Changed | While you build | On a live server | Why |
|---|---|---|---|
| Clothing, tattoos | reconnect | reconnect | a freemode ped that is loaded does not take up a changed collection (reported) |
| Textures of clothes that exist already | leave, `ensure` | reconnect | what is worn keeps its old look: change to something else, wait, change back (reported) |
| Add-on ped | leave, `ensure` | reconnect | nobody may be wearing the model (reported) |
| Weapons, components | reconnect | reconnect | weapon data is read when a client joins and unloaded only as a whole |
| Sound banks and their .rel files | reconnect | reconnect | a bank that is loaded stays as it was (reported) |
| Vehicle layouts | reconnect | reconnect | loaded a second time, entering or spawning a car can crash (citizenfx issue 2969) (reported) |
| Vehicle metas, models of a car | leave, `ensure` | restart | delete every such car first: one that is out points to data that is gone, and the client crashes |
| Handling | `ensure` | `ensure` | a car that is out keeps its old handling: spawn it again |
| Traffic, zones, scenario points | reconnect | reconnect | the population data is unloaded at disconnect; a list set with OverridePopGroups changes with `ensure` |
| Interior (MLO), .ytyp, .ymf | reconnect | reconnect | a type in use is kept: `Keeping existing #typ ... as it is in use` |
| Collision, paths: .ybn .ynv .ynd | reconnect | reconnect | their places in the game are never freed while a client runs |
| A .ymap alone | leave, `ensure` | reconnect | stand far away: to be inside it while it reloads can crash (reported) |
| Texture parents, level metas, timecycle | reconnect | reconnect | they are added at the start and never taken back |
| Animation dictionary .ycd | leave, `ensure` | leave, `ensure` | RemoveAnimDict everywhere first |
| Scaleform .gfx, minimap | `ensure` | `ensure` | released and set up again on every start |
| Models and textures without a .ytyp | leave, `ensure` | leave, `ensure` | what is in memory keeps its old look until nothing uses it |
| Loading screen | reconnect | reconnect | it is only shown while joining |
| Lua, JS, C#, JSON, pages | `ensure` | `ensure` | its state is lost, and resources that depend on it are stopped and not started again: `ensure` them too |
| fxmanifest.lua, a new or deleted file | `ensure` | `ensure` | `refresh` first: the server remembers the manifest and the list of files |
| Pool sizes, game build, OneSync, convars read at the start | restart | restart | `increase_pool_size`, `sv_enforceGameBuild` and `onesync` count when the server starts |

A resource needs what its most demanding file needs. An escrowed one needs the same as its content.

On **Enhanced** only scripts and pages are known to survive `ensure`: let players reconnect for every asset.

## Work fast

1. Keep assets in one resource and the code in another. The code can then be restarted all day.
2. New or deleted files and a changed `fxmanifest.lua`: `refresh`, then `ensure <resource>`.
3. For assets: F8, `disconnect`, connect again. The game itself can stay open.
4. Traffic: tune with `OverridePopGroups`, which reloads with the script: `fivemforge guide population`.

On a live server put asset changes on the next scheduled restart. A map that reloads around somebody, or a car that loses its model while it is out, can crash that client.

## It still shows the old file

1. Another resource streams a file of the same name: `fivemforge check <server folder>` names both.
2. The old copy is in use: `Keeping existing #typ ... as it is in use` in F8. Reconnect.
3. Nobody gets the new file: stop the server, delete its `cache/` folder, start it.
4. One player has the old one: that client's folder `server-cache-priv`.
5. For Enhanced the file belongs into `stream_enhanced/`; it looks nowhere else once that folder is there.

## A restart breaks other resources

`ensure core` stops everything that depends on `core` and does not start it again: `ensure` those too, in order. A resource that others ask for exports should announce its start, and they should ask again: `fivemforge guide events#exports`.

**It also changes the order for everybody who joins later.** A client starts the resources in the order in which the server started them, so one that was restarted comes last. A page that loads files of another resource (`https://cfx-nui-kit/kit.css`) is then there before them and comes up without looks and scripts, until the next full restart of the server. `dependency 'kit'` cures it, but then every `ensure kit` stops those resources too. Without it, let the first such tag stop the page and load it once more when the files are there:

```html
<link rel="stylesheet" href="https://cfx-nui-kit/kit.css"
  onerror="window.noKit||(stop(),noKit=setInterval(function(u){fetch(u).then(function(r){r.ok&&location.reload()},function(){})},250,this.href))">
```

A page that reloads itself every second instead does so half built, posts `ready` each time, and players see it open twice.
