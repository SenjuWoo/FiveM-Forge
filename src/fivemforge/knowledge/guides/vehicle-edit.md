---
title: Change a finished vehicle
summary: Lower a car, widen it, resize it, other wheels, take parts away, add extras, another colour layer, siren lamps, bulletproof glass, your own Python; replace a car of the game; how to undo it
group: vehicles
keywords: edit yft, lower a car, stance, wider track, resize a car, swap wheels, rims, remove roof, convertible, delete bumper, add extra, second colour, interior colour, siren bones, bulletproof glass, replace police car, undo, blender without blender
---
No Blender knowledge needed: the forge opens the model, changes all of its detail levels in the same way, writes it again and compares.

```bash
fivemforge vehicle edit resources/viper --lower 5cm --track 3cm --picture viper.png
fivemforge vehicle edit resources/viper --undo
```

`--picture` draws the car before and after, from every side, with open doors, collision and the far levels. Look at both.

| You want | Option |
|---|---|
| closer to the road, or higher | `--lower 5cm`, `--lower=-5cm` |
| wheels further out | `--track 3cm`; rear wheels by themselves `--track-rear 5cm` |
| a larger or smaller car | `--scale 1.05`, or its length in metres: `--size 4.6`; length, width, height: `--size 4.6,1.9,1.35` |
| other wheels | `--wheels rim.glb` (a model of one wheel), or the `.yft` of another vehicle; `--wheel-radius 0.36`; inner side outside: `--flip` |
| a part away | `--remove boot,bumper_f,extra_1` |
| another part in its place | `--part bonnet=scoop.glb` |
| something that can be switched on and off | `--extra 3=lightbar.glb@0,-0.2,top`; in a script `SetVehicleExtra(vehicle, 3, false)` shows it |
| a part in the second colour | `--paint bonnet=secondary`; layers: `fivemforge data vehicle-paint-layers` |
| inside in the interior colour | `--paint <texture of the seats>=interior` |
| lamps for emergency lights | `--bone siren1@-0.4,0.1,top --bone siren2@0.4,0.1,top`, then `vehicle siren` |
| stronger glass | `--glass bulletproof` (also weak, normal, strong, opaque) |

Several options in one call are one change. Places are metres from the middle of the car: x to the right, y to the front, z up. `top` instead of the height puts it on the car at that place: a roof lies at 0.6 on one car and at 1.2 on another (`reaches_m` in `vehicle model`). The names of its parts: `fivemforge vehicle model resources/viper --full`.

A model that was made on the car keeps its place; one that was made at the origin goes where the old part was, or needs `@x,y,z`.

The resource is changed in place, and `--undo` takes back the last ten changes, also those of `vehicle part`, `kit` and `handling`. A bare `.yft` needs `--out <folder>` and stays as it is. A change that would leave the car with a fault is not written.

## Which way is the right one

| Wish | Way |
|---|---|
| lower for everybody, for good | `vehicle edit --lower`. The wheels need room above them; the answer says how much there was |
| players lower their own car | `fivemforge new mechanic workshop`: stance by script, without touching the model |
| the car sits too high because of its springs | `vehicle handling <resource> --want "lower ride height"` |
| a spoiler players can buy | `vehicle part`, not `vehicle edit`: `fivemforge guide vehicle-tuning` |
| a convertible | roof and body are one mesh on most cars. `--remove` cannot cut it: `--script` with `cut(...)`, below |

## In the place of a car of the game

```bash
fivemforge vehicle replace police cop.glb --out resources --picture police.png
```

Every `police` on the server looks like this, traffic included, and nothing else changes: driving, sound, seats and sirens stay those of the game. `--metas` gives it settings of its own. Take the line out of `server.cfg` and the old one is back.

A car of the game under a new name, to change it afterwards: `fivemforge vehicle new mysultan sultan`. The files come out of the person's own installed game: good for their server, not for passing on.

## Your own Python

For everything without an option. The file runs with the car open in Blender (4.5 and Sollumz, `fivemforge setup blender`); the forge writes, reads back and compares as always.

```python
low, high = car.box()                       # its corners: x to the right, y to the front, z up
# roof off: every face of the body in the highest 25 cm above the seats
n = cut((-0.8, -0.9, high[2] - 0.25), (0.8, 0.35, high[2] + 0.1), only=("chassis", "bodyshell"))
say(f"{n} faces taken away")
a, b = car.box("^bonnet$")                  # a scoop in the middle of the bonnet
y, z = (a[1] + b[1]) / 2, b[2]
box((-0.3, y - 0.2, z - 0.08), (0.3, y + 0.2, z + 0.05), bone="bonnet")
```

`fivemforge vehicle edit resources/viper --script change.py --picture viper.png`

| In the file | Is |
|---|---|
| `cut(low, high, only=None)` | takes away every face whose middle lies between two corners, on all levels |
| `box(low, high, bone="chassis", layer="PRIMARY")` | a painted box that hangs on a part |
| `say(text)` | a line in the answer |
| `car.box("^boot$")`, `car.part("boot")` | the room a part fills; its meshes |
| `bpy`, `np`, `Vector`, `meshes()` | Blender and the opened models |

A cut leaves an open edge: what was behind it can be seen, and nothing closes it by itself. The collision keeps its shape: where the roof was, bullets still stop.

## A real car without its maker

A brought car becomes one of your own world in Blender, before `vehicle new`:

1. **Badges off.** Separate each material into loose pieces (Merge by Distance 0.1 mm, then Separate, By Loose Parts). Emblem, letters, grille slats and plate frames are pieces of their own then.
2. **Own parts over what is left.** Lay them on the body with Shrinkwrap, or with rays from a script: arches from the side around each wheel, splitter and skirts from the lowest hit. Smooth the edge, raw hits are ragged. Cut an arch where the panel under it changes, so that each door carries its own piece.
3. **Inside.** Steering wheel, dials and start screens carry the brand as a picture: replace it.
4. **Mirror caps** often have the material of the door frames and stay grey: give them the paint.
5. **Names.** Search all files for the name of the maker at the end: textures, metas and `vehicle_names`.

## What stays as it was

The farthest level (beyond about 60 m) keeps the old outline when a part goes away. The bones of parts that are gone stay, because scripts may look for them. Damage works as before. What only the game shows: how it drives, whether the tyres touch the wings in a bend.
