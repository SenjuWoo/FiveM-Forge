---
title: Scripts in C#
summary: Projects that build today for Legacy and Enhanced, manifest, events, input from clients, what the runtimes refuse, moving old code
group: code
keywords: c#, csharp, dotnet, mono, net.dll, CitizenFX.Core, BaseScript, IScript, mono_rt2, nuget, visual studio, FromSource, EventHandlers, Tick, vMenu
---
`fivemforge new csharp <name>` makes server, client and unit tests for Legacy, `--set edition=enhanced` for Enhanced. One build runs on one edition. Choose C# when the person wants it or the code exists; for something new Lua or TypeScript run on both editions from one source.

```sh
dotnet test
dotnet publish -c Release    # writes dist/client and dist/server
```

## The two editions

| | Legacy | Enhanced |
|---|---|---|
| Runtime | Mono, C# script runtime v1 | .NET 10 |
| Server project | `netstandard2.0`, package `CitizenFX.Core.Server` | `net10.0`, package `CitizenFX.FiveM.Server` |
| Client project | SDK `CitizenFX.Sdk.Client` (.NET Framework 4.5.2) | `net10.0`, package `CitizenFX.FiveM.Client` |
| File name | must end in `.net.dll` | `.dll` |
| Script class | `class Main : BaseScript` | `class Main : IScript`, start in `Initialize()` |
| Natives | `CitizenFX.Core.Native.API.*` | `Native.*` |
| Events | `EventHandlers["x"] += new Action<...>(...)` | `API.OnNetEvent("x", ...)` or `[OnNetEvent("x")]` |
| Wait | `await Delay(100)` | `await API.Delay(100)` |
| State | unchanged for years | an alpha: names still change, pin the version |

Newer C# syntax works in both: `<LangVersion>latest</LangVersion>`.

## Manifest

```lua
files { 'dist/client/*.dll' }                       -- every library the client part needs
client_script 'dist/client/Meet.Client.net.dll'
server_script 'dist/server/Meet.Server.net.dll'     -- its libraries load from the same folder
```

- Do not ship what the runtime has: `CitizenFX.Core.*.dll` on Legacy; `CitizenFX.Base`, `CitizenFX.Bootstrap`, `CitizenFX.Host*`, `MessagePack*` and `Microsoft.NET.StringTools` on Enhanced. The template's `Directory.Build.targets` leaves them out. `CitizenFX.FiveM.Client`, `.Server` and `.Shared` do belong into an Enhanced resource.
- Client files can be opened by every player and decompiled in seconds: no secrets, no prices.
- `mono_rt2` in a manifest stops the resource: that runtime ended in June 2026. Remove the line and build for v1.
- `fivemforge check <resource> --edition enhanced` for an Enhanced build.

## Input from clients

On Legacy take a value from a client as `object` and test its type yourself. A typed parameter turns a wrong type into an error in the console, once per message of the cheater.

```csharp
EventHandlers["meet:accept"] += new Action<Player, object>(OnAccept);

private void OnAccept([FromSource] Player source, object from)
{
    var host = Input.PlayerId(from);      // null for texts, fractions, numbers out of range
    if (host == null) return;
}
```

- Put `[FromSource]` on the parameter of a named method. Without it the player takes the place of the first value, and every value moves by one.
- The rules that hold for Lua hold here: distance, rate limit, price from the server. `fivemforge guide security`.

## Traps

| Symptom | Cause |
|---|---|
| the resource starts and nothing happens | the file does not end in `.net.dll` (Legacy), or the class does not derive from `BaseScript` or `IScript` |
| `Could not load file or assembly` on clients | the library is missing under `files` |
| the game stutters | a `Tick` without `await Delay(...)` runs every frame |
| `Mixed-mode assemblies are not allowed` | Enhanced: set `PublishReadyToRun` to false |
| `P/Invoke is not allowed` | Enhanced: a library calls Windows itself; use one that does not |
| `C# Legacy backwards compatibility mode` | Enhanced runs an old server file through a compatibility layer; build it new when you can |

## Tests

The simulator of the forge runs Lua only; `fivemforge real <resource>` loads the built server file into the genuine FXServer, without players. Keep the rules in classes without natives and test those with `dotnet test`; the template shows it with `Invites`, `RateLimit` and `Input`. A build without errors proves that names and types exist, not that the script works: start it once on a test server, `fivemforge guide server`.

## Old code

1. Old project files with a list of every `.cs`: make the template, copy the sources in.
2. References to a `CitizenFX.Core.dll` in some folder: delete them, the packages replace them.
3. `fx_version` below `cerulean`: raise it, and write `https://` instead of `http://` where the page posts to the script.
4. For Enhanced: keep the rules, write the thin part around them new. Names of natives stay, classes such as `World` and `Game` are different.
