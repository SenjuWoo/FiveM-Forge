---
title: Editor with natives, types and formatting
summary: Lua language server that knows FiveM, StyLua, typings for JavaScript and TypeScript
group: code
keywords: vscode, visual studio code, cursor, lua language server, luals, luarc, stylua, intellisense, autocomplete, typings, tsconfig, jsconfig
---
`fivemforge setup editor` fetches the native definitions (about 5 MB, pinned). `fivemforge editor <server or resource>` then writes the settings. Run it on the folder you open in the editor: for a server that is the server folder or its `resources` folder.

| File | What it does |
|---|---|
| `.luarc.json` | FiveM's Lua syntax, natives of the game and of FiveM, the runtime functions, ox_lib when a resource uses it |
| `stylua.toml` | formatting for FiveM's Lua (`syntax = "CfxLua"`) |
| `.vscode/settings.json`, `extensions.json` | the formatter, the two extensions to install |
| `jsconfig.json` or `tsconfig.json` | only with JavaScript or TypeScript: one per side, so a client file cannot see server natives |

Files that exist stay as they are; `--force` replaces them. `--edition enhanced` sets Lua 5.5, the version FiveM for GTAV Enhanced runs.

## Which extension

VS Code and its relatives: `sumneko.lua` (Lua language server) and `JohnnyMorganz.stylua`. Do not install another FiveM Lua extension beside them: two servers give two sets of warnings.

At the first start the language server asks whether to trust and load the plugin named in `.luarc.json`. It is what teaches the server FiveM's extra syntax; without it `?.` and the lines of a manifest are reported as errors.

## Share it with a team

`.luarc.json` holds paths of one PC. To commit it, set the environment variable `CFX_LUALS_ADDON` to the folder that the command prints under `share`, on every PC, and run `fivemforge editor <folder> --force` once: the file then refers to the variable. Otherwise add `.luarc.json` to `.gitignore`.

## TypeScript and JavaScript

- The typings are `@citizenfx/client` and `@citizenfx/server`. Installed in the resource's `node_modules` they are used from there, otherwise from the forge's copy.
- They describe natives as the game answers: several results come as an array, vectors as `[x, y, z]`.
- FiveM runs JavaScript, never TypeScript: a build step writes the files the manifest names.

## Without an editor

`fivemforge check <resource>` finds the same mistakes and more (wrong side, unsafe events, missing files). The editor is for typing, the check decides.
