# {{title}}

`/meet <id>` asks another player to come over. If they accept in time, the place is marked on their map. The server reads the position itself and only sends it after both agreed.

--@if edition=legacy
This build is for FiveM for GTA V Legacy.
--@else
This build is for FiveM for GTA V Enhanced. Its packages `CitizenFX.FiveM.Client` and `CitizenFX.FiveM.Server` are an alpha: expect names to change when you raise the version.
--@end

## Build

Needs the .NET 10 SDK or newer.

```sh
dotnet test
dotnet publish -c Release    # writes dist/client and dist/server
```

## Install

1. Copy `fxmanifest.lua`, `dist/` and `locales/` as `{{name}}` into `resources`.
2. Add `ensure {{name}}` to `server.cfg`.

Needs a FiveM server with OneSync. Settings in `server.cfg`, above `ensure {{name}}`:

```cfg
set {{name}}:inviteSeconds 30
set {{name}}:blipSeconds 120
setr ox:locale de
```

## Change it

| Folder | What |
|---|---|
| `Server/Main.cs` | command and events; what a client sends is checked here |
| `Server/Invites.cs`, `Server/Guard.cs` | the rules, without anything of the game |
| `Client` | what the player sees, texts from `locales/` |
| `Tests` | unit tests of the rules |
