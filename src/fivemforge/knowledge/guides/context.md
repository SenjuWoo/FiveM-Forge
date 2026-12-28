---
title: Who calls what
summary: Callers and definitions across resources
group: code
keywords: context, callers, providers, references, change impact, exports, events, NUI
---
## Scope

```text
fivemforge context . shop:buy --exact
fivemforge context . my_shop
fivemforge context . --resource my_shop --kind callback
```

Start at the server root for cross-resource results. A symbol query searches names without regard to case. Use `--exact` to match the whole name literally. A resource name without `--exact` shows that resource's own interfaces and direct connections; a unique `provide 'alias'` in a manifest resolves to its owner for the same impact view, and when several resources provide the same alias the answer lists them under `ambiguous` instead of guessing. Matching includes manifest dependencies, script imports, provider aliases, exports, events, callbacks, NUI routes and commands. `--resource` reads just the named resource's scripts and omits outside callers. Use `--limit N`, `--offset N` (or follow `matches.next`) or `--full` to see more.

Open the listed relative paths at the indicated lines. Check both ends and run `fivemforge check` and `fivemforge test` on each resource you edit. The results are static candidates. Check the skipped counts and look separately for computed names, aliases in source code, custom wrappers, inline HTML, unlisted modules and other languages. In Lua, immutable local aliases of the recognised APIs are followed (`local register = lib.callback.register; register('shop:cached', handler)`); an alias call whose alias was reassigned or shadowed, or whose name argument is not literal, is counted in `skipped.unresolved_calls` so an empty list is not mistaken for no callers. The scan uses declared Lua, JavaScript and TypeScript (`.ts`/`.tsx`) files up to 2 MiB (C# is explicitly excluded). Local `@resource/file` imports inside the scanned tree are resolved under the consuming resource and side; unresolved, excluded, ambiguous, missing or out-of-tree imports are counted in `skipped`. Escrow is skipped, and the project's `ignore_dirs`, `skip` and `scripts_only` are honoured. No server is started and no index is written.

## NUI calls

In a page script the scan recognises direct `fetch` and `$.post` calls to the own resource's NUI URL and literal calls to local functions whose first argument becomes the URL path after `GetParentResourceName()`, including guarded browser fallbacks such as `const res = typeof GetParentResourceName === "function" ? GetParentResourceName() : "store"` (and `window.GetParentResourceName`). Keep the helper and its call in the same file. It folds template strings, `+` concatenation and adjacent static fragments, and follows locally constant host aliases declared from `GetParentResourceName()` (`const host = GetParentResourceName()`); a reassigned or shadowed host is not trusted. Ordinary external URLs such as `https://example.com/...` are excluded. Both `fetch` and `$.post` are recognised (template literal or `+` concatenation, folding adjacent static fragments), and matches keep the path and line. Cross-file helpers, computed routes and nested or shadowed functions need manual review.
