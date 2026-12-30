---
title: Asset Escrow
summary: What is protected, what must stay open, what breaks, upload, buyers, Enhanced
group: assets
keywords: escrow, asset escrow, escrow_ignore, tebex, sell script, protect code, encrypt, fxap, entitlement, keymaster, portal, created assets, lua54, buyer config, obfuscate
---
## What it does

| Protected | Readable for everybody |
|---|---|
| `.lua`, `.yft`, `.ydd`, `.ydr` | pages, JS, C#, `.ytd`, `.ymap`, `.ybn`, `.ytyp`, metas, `fxmanifest.lua` |

The file is encrypted and runs only on servers whose licence key belongs to an account that owns the asset. It is no safe: tools that turn protected Lua back into readable code are public. No webhooks, tokens or keys inside, and the server still checks every event.

## Prepare the resource

```lua
lua54 'yes'         -- only in a resource for escrow: a support page still lists it. At run time it does nothing

escrow_ignore {
    'config/*.lua',
    'locales/*.lua',
    'bridge/**/*.lua',
    'server/open.lua',
    'client/open.lua',
    'stream/**/*.ymap',
    'stream/**/*.ybn',
}
```

- Open: configuration, languages, everything that touches a framework, and one `open.lua` per side with the functions a buyer may change (notifications, money, logs). The protected code calls these.
- Protected: the logic.
- Maps: name `.ymap` and `.ybn` even though they are not encrypted. Random streaming crashes went away with it (citizenfx issue 3985, open).
- Frameworks only in `bridge/`: a buyer with another framework writes one file instead of asking you.

`fivemforge check <resource>` with an `escrow_ignore` in the manifest also reports settings that stayed closed and maps that are not named (`ESCROW-OPEN`) and models of an unlucky size (`STREAM-ESCROW-SIZE`).

## What breaks

| Breaks | Seen as | Do |
|---|---|---|
| `LoadResourceFile` and `load`, ox_lib `require` or `lib.load` on a protected file | `syntax error near '<\1>'` | name the file in the manifest, or in `escrow_ignore` |
| another resource that reads your Lua as text | the same | keep shared data in JSON or in an open file |
| line numbers in errors | `?` or `=?` instead of the file | give your own errors a code: `error('SHOP-12 no price')` |
| `resource_type` with a table in the manifest | syntax error at the first start | leave it out |
| a model that ends just below a step of 512 KiB | client crash `Streamer crashed on requesting` | `check` finds it; one more vertex or one mip less moves the size |
| Lua compiled with `string.dump` | `bad binary format` | upload the source; FiveM's Lua refuses bytecode |

## Upload

1. `fivemforge package <resource>` makes the zip. At most 1 GB.
2. A person uploads it: portal.cfx.re, Created Assets, Add Asset. This needs the seller's account.
3. **Processing** takes up to two hours; after six, upload again. **Failed**: click the state for the reason. **Active**: usable.
4. First as **Release Candidate**: install it on your own server (your account owns the asset), use every part once, then make it the full release. Five versions can exist side by side.
5. Sale: a Tebex package of the type FiveM Asset, or the Cfx Marketplace. A created asset cannot move to another account.

When it stays Failed without a clear reason (a way other sellers report): upload with `escrow_ignore { '*', '*/*' }`. When that passes, halve the list until the file is found.

## At the buyer

| Console | Do |
|---|---|
| `You lack the required entitlement to use ...` | the key in `server.cfg` belongs to another account: use one of the account that bought it, or transfer the purchase once |
| `Failed to verify protected resource ...` | a file changed or is missing. The hidden `.fxap` gets lost by FTP: copy the zip and unpack it on the server |
| `syntax error near '<\1>'` | the resource loads one of its protected files as text: tell the author |
| the server crashes with every protected resource | Linux artifacts 37346 to 37389: update |

Escrowed models cannot be converted, shrunk or checked: ask the author.

## Enhanced

Works since 2026-12-03 (Cfx.re, [RFC 669](https://github.com/citizenfx/rfc/discussions/669)); the server build has to be from that day or later. The page [legacy-vs-enhanced](https://docs.fivem.net/docs/developers/legacy-vs-enhanced/) still says "Not implemented yet" (2026-12-29), which is out of date.

- **Author:** an upload made for Legacy is converted by itself. For an older upload press **Upgrade** on the Assets page. One asset may hold a resource for each game; the `game` line of the manifest says which.
- **Buyer:** the portal has one download button for each game. No Enhanced button but an **Upgrade** button: press it, it helps every owner. Neither: the author has to upload a version that works.
- When the conversion fails there is **no message**, only no Enhanced version. Convert it yourself first (`fivemforge asset convert <resource> --to enhanced`) and see what is refused.

How a protected resource behaves in an Enhanced client was not tried here.
