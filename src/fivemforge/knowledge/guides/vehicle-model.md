---
title: A vehicle model from a mesh
summary: What a glb, fbx, obj or blend needs to become a drivable car: names of the parts, materials, size, budget; how to read the pictures; bones and collision for Blender work
group: vehicles
keywords: car model, yft, _hi.yft, blender, sollumz, zmodeler, glb to yft, convert car model, bones, skeleton, wheels, doors, glass, collision, lod, polygons, paint, wheel size, floating car
---
```bash
fivemforge vehicle model viper.glb                                   # what it recognises, writes nothing
fivemforge vehicle model viper.glb --picture parts.png               # every part with a number, for files without names
fivemforge vehicle new viper viper.glb --like sultan --picture viper.png
fivemforge vehicle model resources/viper                             # bones, doors, triangles, problems
```

It makes both `.yft` files and the `.ytd`: skeleton, doors and bonnet that open, wheels, breakable windows, lamps, gauges, number plate, collision, five detail levels, seats. Everything is read back and compared. Look at the picture before you go on.

## Prepare the mesh

Nothing is required: a single welded mesh works, with wheels cut out by shape and doors that do not open. The more parts are separate objects with telling names, the more works.

| Object name contains | Becomes |
|---|---|
| wheel, tyre, rim | a wheel; the position decides which. Rims and tyres stay together |
| door, bonnet or hood, boot or trunk | a panel with a hinge |
| windscreen, window, glass | breakable glass |
| headlight, taillight, brake light, indicator, reversing light | a lamp that lights up |
| bumper, fender, mirror, handle, exhaust | the matching bone |
| steering wheel | turns, and the driver sits behind it |
| dials, gauge, speedo | the instruments: the game draws moving gauges on it. Another style: `--dials banshee`, all of them: `fivemforge data vehicle-dials` |
| siren1 to siren20 | emergency lights, see `fivemforge guide sirens-liveries` |
| extra_1 to extra_14 | parts a script can switch |

Left, right, front and rear come from the position, not from the name. A wrong guess: `--parts Cube.004=boot`. No useful names at all: the numbered picture, then `--parts "#12=door_dside_f,#7=bonnet"`.

A motorbike needs `handlebars` and `fork` as objects of their own to steer, a trailer finds its wheels by itself, a boat needs `propeller` or `rudder` only when they shall move.

| Material name contains | Becomes |
|---|---|
| paint, body, carpaint | the colour set in the game. Others: `--paint "Material.001"`. The second colour: `--paint2 "Material.002"` |
| glass, or alpha below 0.6 | window |
| tyre, rubber, rim, light, plate, interior, leather | the matching shader |

A body whose colours are painted into one texture cannot change colour in the game; the answer says so.

## Read the answer

- `size` first. A car is 4 to 5 m long; `--length 4.6` corrects a file without real units.
- `front`: when it is a guess, look at the picture; `--forward -y` turns the car.
- `notes` names what is missing, for example no glass or welded wheels.
- `wheel.radius` around 0.33 m. `wheelScale` in vehicles.meta fits when it is about 0.76 x this.

The picture shows the car, the car with open doors, the bones, the collision (green body, blue glass) and the lower detail levels. Check: doors open outwards on their hinge, wheels sit in the arches, glass is where windows are, the far model still has the shape of the car.

## Budget

| Level | Triangles | Seen |
|---|---|---|
| close-up (`_hi.yft`) | 60,000 to 150,000 | within 5 m |
| high | a third to a half of it | up to 15 m |
| medium | half of high | up to 30 m |
| low | half of medium | up to 60 m |
| very low | under 1,000 | beyond |

There is no official limit. The usual mistake of converted cars is the same mesh on every level: full cost for a car 200 m away. `--triangles 80000` limits the close-up model, `--texture 512` the textures. Seats, linings and the underbody give way first, paint last: a door that loses 15 % of its triangles has dents in every reflection. When the limit is too low for the paint alone, raise it. Look at the doors from the side in even light.

On the far levels small parts become plain boxes and wheels become drums. A body that looks torn there usually holds seats and paint in one object: separate them (in Blender: Separate, By Material).

A sculpt or scan with a million triangles is reduced, but clean topology made for games looks better than an automatic reduction.

## By hand in Blender

For parts the converter does not make, use Blender with Sollumz (`fivemforge setup blender`): Blender 4.2 or newer (tested with 5.3.1 and Sollumz 2.9.1; the setup brings it when there is none). What costs people days:

- Bones are found by their exact lower-case names; import a car of the game of the same kind and keep its skeleton.
- Driver side is left, -X; front is +Y; metres; scale applied on every object.
- Meshes hang on bones through vertex groups, wheels and collisions through a *Copy Transforms* constraint. Sollumz ignores *Child Of*.
- Every detail level needs the vertex group, else distant doors stay behind.
- A part only moves or breaks with `Use Physics` on its bone, a collision linked to it and a collision material.
- Exactly one bound composite, else the car has no collision and falls through the road.
- Doors need a limit-rotation constraint: about 72 degrees, driver side negative.
- One wheel, front left, marked as wheel mesh. The game copies and mirrors it.
- The texture name in the game is the file name of the image. An image that was never saved to a file exports without a name.
- Lamps carry their number in the alpha of the vertex colour; tools that convert vertex colours destroy it.
- A second UV map is needed for dirt, a vertex colour layer for damage. Missing ones look stretched or black.

`fivemforge vehicle new viper viper.yft --like sultan` turns the export into a resource, `vehicle check` compares bones and materials with game cars of the same type.
