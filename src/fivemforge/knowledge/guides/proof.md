---
title: Proof on the genuine server and in the real game
summary: Server code in the genuine FXServer without a key, what the simulator does differently, a test resource that measures every asset in the game
group: server
keywords: proof, real, genuine, FXServer, without licence key, monitor mode, simulator differs, parity, probe, golden samples, asset test, does it load, localGame, test in game, checklist, result.json, bigint, manifest stops
---
| Question | Proof | Needs |
|---|---|---|
| Do my scripts do what they should, with players? | `fivemforge test`, `fivemforge boot` | nothing |
| Does the genuine server run my server code the same way? | `fivemforge real <resource>` | the server package, no key |
| Does it run on the genuine server together with what it needs? | `fivemforge server start`, then `fivemforge live restart <resource>` | the owner's licence key |
| Do my models, clothes, sounds, maps load in the game? | `fivemforge probe` | a person with the game |

## real

```
fivemforge real resources/[local]/shop
fivemforge real shop --lua "exports[GetCurrentResourceName()]:price('water')" --set shop:tax=3
fivemforge real shop --run "stock water" --seconds 10
fivemforge real shop --compare
```

It copies the resource into a throwaway folder and starts the FXServer of the server package in monitor mode, the mode txAdmin lives in. Lua, JavaScript and C# run in the genuine engine. After `--seconds` the whole process tree is ended, and errors come back in the shape `boot` uses. `--compare` also runs the Lua in the simulator and lists what the two printed differently.

What this mode cannot do:

- Other resources. There is one, and it is called `monitor`: `exports.shop` finds nothing, `exports[GetCurrentResourceName()]` does. A resource with dependencies is therefore refused: `fivemforge guide proof with-dependencies`.
- Players, entities, buckets. For these: `fivemforge boot`.
- `TriggerClientEvent`, writing `GlobalState`, `AddStateBagChangeHandler`: they end the server here with `Assertion failure: instance.GetRef()`, reported as a crash. On a normal server they work.
- `GetHashKey` returns 0; `joaat` and backticks work.

The code runs with your rights on this PC, so foreign code goes through `audit` first; `--trust` skips that. Requests to other machines are refused and listed. `--network` lets them out, and with them txAdmin's own registration request to cfx.re and, after a crash, the upload of a crash dump of some hundred megabytes. Use it only when the script needs the internet to be tested.

## With dependencies

Without a licence key the genuine server starts in monitor mode only, so a script that needs `oxmysql`, `ox_lib` or a framework has two ways:

1. **The simulator**, no key: `fivemforge boot <resource>` and `fivemforge test <resource>` start it with its dependencies, a database and players. Lua only.
2. **The genuine server on this PC**, with the person's own key in `secrets.cfg` of that server (they write it, nobody else sees it):

```
fivemforge server create myserver --framework qbox   # or a server that exists
fivemforge live install myserver
fivemforge server start myserver
fivemforge live restart shop                         # rescans the manifest, restarts, returns the errors
fivemforge live lua "exports.shop:price('water')"    # any server-side Lua
```

None of these needs a player. What only happens with somebody connected still needs the game: `fivemforge guide live-testing`.

## Where the simulator differs

More than 1100 small cases run in both engines: order of threads, events, promises, exports, msgpack, json, number and text formats, error texts, storage. What was different is fixed, except these:

- **A number of the wrong kind** for a native. The genuine server takes the raw bits: `SetResourceKvpInt('a', 5.0)` stores 1084227584. The simulator converts and warns. Write `math.floor(x)` or `x // 1 | 0` for whole numbers, `x + 0.0` for floats.
- **Files.** Writing with `io.open` works in the simulator and is refused under `real`; `fivemforge guide lua files-and-permissions` has the rules. `SaveResourceFile` works in both. Give it -1 as the length: a number larger than the text makes the file that long on the genuine server.
- **Names the simulator lacks**: `io.stdout`, `io.stderr`, `io.stdin`, `os.rdtsc`, `Citizen.Graph`, `require 'lmprof'`.
- **Small print**: `debug.getinfo` calls some built-in functions Lua instead of C, and the error of `os.time` names another missing field.
- JavaScript and C# do not run in the simulator at all. Only `real` runs them.

## What the genuine runtime does

Measured on FXServer 38435; `check` and the simulator know most of it.

Manifest, Legacy server:

- `true`, `false`, `nil`, a function, or a table inside a table as a value ends the manifest without a message. Nothing below that line is read. Enhanced accepts them. `check` reports MANIFEST-VALUE.
- A script that two entries match runs twice (MANIFEST-TWICE), typically a file named once and once more by `*.lua`.

Lua:

- `Wait('0')` with a text puts the thread to sleep for good.
- `TriggerEvent` returns a large number, not `true`. Test it with `if`, never with `== true`.
- More than 50 server natives exist on Enhanced only and are nil on a Legacy server, for example `SetVehicleFixed` and `SetVehicleEngineHealth`. `fivemforge native <name>` says so.

JavaScript:

- `throw 'text'` in a timer hides the text; `throw new Error('text')` shows it.
- A Lua export that returns `nil, 'reason'` arrives as `{ 2: 'reason' }`. Return one table from exports that JavaScript calls.
- A Lua vector arrives as raw bytes. Send `{ x = v.x, y = v.y, z = v.z }`.
- `IsDuplicityVersion()` gives 1, not `true`. A BigInt cannot be sent. `null` for a text argument throws.
- `Wait`, `Delay`, `LocalPlayer`, `emitLatentNet` and `__dirname` do not exist on the server.

## probe

A person starts the game, the rest runs by itself. Three ways to the same result:

| Way | Good for |
|---|---|
| `fivemforge probe golden --out forge_golden` | does everything the forge makes work in the game? One small asset of each kind in one resource, with `CHECKLIST.md`: `guide proof golden-results` |
| `fivemforge probe make <resource> --out my_probe` | your own cars, clothes, maps: a copy that tests itself |
| `fivemforge probe run <resource>` | a resource on your test server while somebody plays there; needs `fivemforge live install` |

Without a server, Legacy only: copy the folder to `FiveM.app/usermaps/resources/`, start FiveM, press F8, type `localGame forge_golden`. With a server: copy it to `resources/`, `ensure` it, join. The server must have at most 10 slots, because the probe moves the player around.

It then spawns, wears, plays and enters every asset and compares with what the files promise: model, size, collision, handling, seats, tuning parts, rooms and portals, clothing pieces, weapon damage and components, sound, animation clips, textures. That takes seconds per asset. Then it shows them one by one and asks what only eyes can judge: **Y** yes, **N** no, **Delete** ends. `/probe look` asks again, `/probe` does everything again.

It pushes a prop that may fall, walks from the street through the door of an interior, drives, and listens to a radio station in a car. On a test server it also takes a picture of every asset into `pictures/`; without a server nothing can be saved, so there are none.

```
fivemforge probe read --out report                                 # the newest client log of this PC, and a page
fivemforge probe read myserver/resources/forge_golden --out report # with a server: with the pictures
```

`read` says what failed, why, and what to do. After a crash it names the asset that was loading; when the player joins again, the probe leaves that one out and goes on.

## Golden results

The samples: a crate that falls and a map that places it, an interior in the open, one behind a wall of the game (`map open`, only when the PC has the game), one under the map (`map place --instance`), a car with a wing and skirts and an own siren, a station on the radio wheel, a sound, a vest, a tattoo, a pistol, an animation, and a page over the game.

`probe read` writes down which kinds had no failed step. From then on every answer that makes such a file carries a line `proof`: `a sample of this kind (car) worked in the game`, with date, build and version, or `not proven in the game yet`. `fivemforge probe proven` lists both. A sample that worked says the way of making it is right; it says nothing about your model: `probe make` does.

## What one run does not prove

- One edition. Do it on Legacy and on Enhanced; the files are different ones. Interiors are left out of the Enhanced samples, because a new interior still crashes that client.
- The first load. Clothing, weapon and ped data is read when a player joins: reconnect after a change. Then test once more after a restart of the game, when the files come from the cache.
- Many players, long distances, other mods. Leave the resource on the test server for an evening.
- A picture shows one moment from one side. Flicker, sound and feel are the questions to the person.
- Particle effects and peds are not among the samples, since the forge changes them and does not draw them: use `probe make` on yours.

Steps whose behaviour in the game nobody has confirmed yet: `plays` for a sound (the game may report an unknown name as finished at once or not at all), `rooms` for interiors (the count includes `limbo`) and the clothing pieces (the probe takes it that `HaveAllStreamingRequestsCompleted` never becomes true for a piece whose file is missing: a green result there needs one look, or one run with a file taken out). When only one of these fails and your eyes and ears say it works, trust them and report it.
