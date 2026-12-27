---
title: Scripts in TypeScript and JavaScript
summary: Setup with esbuild, what the two sides can do, calling ox_lib, oxmysql and exports, source and await, tests, Enhanced
group: code
keywords: typescript, javascript, js, ts, node, esbuild, webpack, webpack_config, yarn, npm, citizenfx types, onNet, emitNet, exports, global.source, bundle, node_modules, vite, tsc, rebuild, cache
---
`fivemforge new typescript <name>` makes a finished setup: typed network events, checked input, a build, tests on Node. The built files are included, so it runs before you installed anything.

```sh
npm ci
npm run watch    # dist/ after every change; then `ensure <name>` in the server console
npm run check    # types, build, tests
```

## What runs where

| | Server | Client |
|---|---|---|
| Engine | Node 22 on Legacy, Node 26 on Enhanced | plain V8: no `require`, `fetch`, `window`, `Buffer`, `process` |
| Files | classic scripts: a top-level `import` or `export` fails | the same |
| Build | one file, `--platform=node --target=node22 --format=cjs` | one file, `--platform=browser --target=es2022 --format=iife` |

- Name the built file in the manifest, never a `.ts`.
- Build on your PC and put `dist/` under version control. The builder resources `yarn` and `webpack` (an old webpack 4) are gone on Enhanced; on Legacy they build during the start.
- `node_version` in the manifest does nothing any more. `node_modules` does not belong on the server when you bundle.
- Bundled as above, a top-level `await` does not compile. Start async work in a function.

## The webpack builder on Legacy

A `webpack_config` line in the manifest makes the server's `[system]/[builders]/webpack` resource build that resource before it starts, on Legacy only. Before every start the builder compares its cache file `cache/<resource>/<config>.json` with the files webpack read when it last built: mtime, size, inode (`webpack_builder.js`, `shouldBuild`). No cache or any input changed: it builds, then starts the resource. Unchanged: it starts without building.

- `dist/` holds outputs, not inputs: a hand edit of a committed `dist/server.js` stays across server and resource restarts.
- Editing a source file webpack read (`src/`, a `package.json` it resolved, a dependency under `node_modules`) makes the next start rebuild and overwrite `dist/`.
- To fix a bug inside a bundled package, patch it in `node_modules` and in `dist/`. `node_modules` is usually ignored by git: commit the patched file with `git add -f` or bump the package. Patching only `dist/` comes back broken at the next rebuild.
- Without the yarn CLI, webpack 4's Node API still runs on a current Node with `NODE_OPTIONS=--openssl-legacy-provider`, or with the `md4` → `sha256` `crypto.createHash` shim the builder itself uses.

## source and await

```ts
onNet('shop:buy', async (item: unknown, count: unknown) => {
  const src = source;                       // first line: after an await it is somebody else
  if (typeof item !== 'string' || !Number.isInteger(count)) return;
  const row = await oxmysql.single('SELECT price FROM shop WHERE item = ?', [item]);
  if (!DoesPlayerExist(String(src))) return;
});
```

- Write `unknown` for everything a client sends. A type like `count: number` checks nothing at run time.
- `Number.isInteger` refuses NaN, Infinity, texts and fractions in one call. Then check the range.
- Player ids are numbers in events and texts in natives: `GetPlayerName(String(src))`.

## Lua and JavaScript together

| Topic | JavaScript |
|---|---|
| call an export | `exports.ox_inventory.AddItem(src, 'water', 1)`: a dot, Lua uses a colon |
| offer one | `exports('getPrice', (item: string) => prices[item])` |
| several results from Lua | arrive as an array |
| `vector3` | arrives as `[x, y, z]`; so does the result of `GetEntityCoords` |
| Lua table `{ 'a', 'b' }` | array; `{ [5] = 'a' }` becomes an object with text keys |
| export that waits | returns a promise: `await` it |
| state bag | `Entity(car).state.set('fuel', 80, true)` |

After an answer from a Node library (file, socket, HTTP server) natives fail with `No current resource manager`. Wrap them: `setImmediate(() => emitNet('shop:ready', src))`.

## ox_lib and oxmysql

Both have packages with types: `npm i -D @overextended/ox_lib @overextended/oxmysql`. The resources themselves must run on the server.

```ts
import { onClientCallback } from '@overextended/ox_lib/server';
import { oxmysql } from '@overextended/oxmysql';

onClientCallback('garage:list', async (player: number) => {
  const owner = GetPlayerIdentifierByType(String(player), 'license');
  return oxmysql.query<{ plate: string }[]>('SELECT plate FROM cars WHERE owner = ?', [owner]);
});
```

```ts
import { notify, triggerServerCallback } from '@overextended/ox_lib/client';

RegisterCommand('cars', async () => {
  const cars = await triggerServerCallback<{ plate: string }[]>('garage:list', 0);
  notify({ title: 'Garage', description: cars?.map((car) => car.plate).join(', ') ?? '-' });
}, false);
```

Frameworks have no typed packages of their own here: `exports.qbx_core.GetPlayer(src)` works and returns `any`. Put these calls into one file.

## Tests

The simulator of the forge runs Lua only. What does run for a TypeScript resource:

| Check | Finds |
|---|---|
| `npm run typecheck` | wrong natives, wrong event values, against the official typings |
| `npm test` | rules, hostile input and floods, against the built server file on Node |
| `fivemforge real <resource>` | the built server file in the genuine FXServer, without players: does it load, what does it print |
| `fivemforge check <resource>` | manifest, natives that do not exist on this side or edition, missing files |
| `fivemforge ui <resource>` | the page |

`tests/fxserver.ts` of the template is a small stand-in for the server: add the natives your script uses. Keep rules in files without natives, then a test needs no stand-in at all.

## A loop

```ts
const delay = (ms: number) => new Promise<void>((done) => setTimeout(() => done(), ms));

const tick = setTick(async () => {
  await delay(500);                         // without it the function runs every frame
  if (!IsPedInAnyVehicle(PlayerPedId(), false)) clearTick(tick);
});
```
