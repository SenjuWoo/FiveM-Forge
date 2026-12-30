# Vehicles

- **Change a finished car**: `fivemforge vehicle edit <resource or .yft>` with `--lower 5cm`, `--track 3cm`, `--size 4.6` or `--scale`, `--wheels rim.glb`, `--remove boot`,
  `--part bonnet=scoop.glb`, `--extra 3=box.glb@0,-0.2,top`, `--paint bonnet=secondary`, `--bone siren1@-0.4,0.1,top`, `--glass bulletproof`, several at once. A car of the
  game, a bought one that is not escrowed, or one of your own. The answer names what was done and any difference nobody asked for; pictures before and after; `--undo` is the way back.
  `--script change.py` cuts, moves and paints with a few words of Python.
- **Tuning parts for the real tuning menu**: `fivemforge vehicle part <resource> ducktail.glb --slot spoiler` writes the model, its collision and detail levels, the kit, the id and the
  name in the menu. `--generate wing,skirts` draws lip, wing, race wing, splitter, skirts, roll cage and roof rack on the car itself. `fivemforge vehicle kit <resource>` lists them,
  `--remove` takes one out.
- **In the place of a car of the game**: `fivemforge vehicle replace police mymodel.glb`.
- **More than cars from a mesh**: motorbikes, trailers (with `--body`), boats, trucks with three or four axles.
- **Cars without a model**: `--body` sedan, coupe, hatchback, suv, van, pickup, truck, sports, muscle, supercar: each with its own shape, doors, seats and wheels.
- **Meshes without names**: `fivemforge vehicle model car.glb --picture parts.png` puts a number on every part; `--parts "#12=door_dside_f"` says what it is.
- **Second paint, dials, better far models**: `--paint2 <material>`; `--dials` puts the moving gauges of the game on your dashboard; far detail levels keep the outline, lamps
  and mirrors no longer turn into blocks; doors show inner sides; panes break; dents follow the shape of the body.
- **Handling in words**: `fivemforge vehicle handling <resource> --want "more grip, less top speed"`, in English, German or Spanish; it shows what it understood and the numbers before
  and after.
- **A workshop**: `fivemforge new mechanic workshop`: parts, paint, neon, window tint, plates, rims, extras, liveries, stance and engine, for Qbox, QBCore, ESX, ox_core and without a
  framework. Prices, place and owner are checked on the server; the work is kept under the plate.
- **New tables**: `fivemforge data vehicle-slots`, `vehicle-bones`, `vehicle-shaders`, `vehicle-paint-layers`, `vehicle-lamps`, `vehicle-dials`.
- **`vehicle check` finds more**: a detail level that is nearly empty, needles that stand still because `dashboardType` and the texture differ, tuning parts that hang beside the car,
  model files nothing names.
- **New guides**: `vehicle-edit`, `vehicle-tuning` (also number plates and armed vehicles).

Repaired: `vehicle new` took every car of a folder instead of the one it was asked for; gears were written as fractions; a mesh with vertex colours lost its paint and its glass.

Not in it: helicopters, planes and turrets from a mesh. A finished `.yft` of them works as before.
