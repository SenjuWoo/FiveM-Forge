---
title: Collision of maps, interiors and props
summary: ybn or embedded, shapes, flags, surface materials, room numbers, falling through the floor, invisible walls
group: maps
keywords: ybn, collision, fall through floor, falling through map, invisible wall, bounds, bvh, composite, material, footsteps, hi@, stairs, cover, physics
runs: yes
---
`map mlo` and `map prop` write all of this. The guide is for reading `map check`, for files of others and for work in Sollumz.

## Where it lives

| Object | Collision |
|---|---|
| prop | inside the `.ydr`; the archetype's `physicsDictionary` is the name of the model |
| interior | one `.ybn`; its name is the `physicsDictionary` of the MLO archetype and stands in `physicsDictionaries` of the ymap |
| terrain and buildings of the game | `.ybn` files per area: the base file has the simple collision (often one solid box over a block), `hi@name.ybn` is the high-detail one for bullets and feet (thin wall panels) and `ma@name.ybn` the medium one; base and `hi@` both load |

The root of a file is always a composite. Below it:

| Shape | For |
|---|---|
| `GeometryBVH` | triangles of things that never move: floors, walls, furniture |
| `Box`, `Sphere`, `Capsule`, `Cylinder` | cheapest; use them whenever they fit |
| `Geometry` (convex hull) | movable props; no hollow shapes, so take several hulls |

Triangles are seen counter-clockwise from the side that is touched. A reversed floor lets people through from above.

## Flags

Each part has two sets: what it is, and what collides with it. Parts without flags do nothing (COL-FLAGS).

| Part | is | collides with |
|---|---|---|
| walls, floors, furniture | 62 | 133414592 |
| visible steps of a stair | 30 | 133414464 |
| invisible ramp over the steps, for feet and wheels | 1073741824 | 65012224 |

`fivemforge data collision-flags 62` names the bits. Give a stair both parts: with steps only, people and carts hop.

When an area has a `hi@` or `ma@` file, change every variant. Bullets that hit air are the sign that only one was edited; a doorway blocked in the game while `map check` is quiet means the building's own base or `hi@` `ybn` still has a box across it. Stream a modified copy with the same file name; `fivemforge guide mlo-edit` has the steps.

## Materials and room numbers

Every surface has a material for sound, dust and bullet marks: `fivemforge data collision-materials metal`. The same record holds the number of the room, and that is how the game knows where somebody stands.

- The number is the index of the room in the ytyp, from 1 to 31. 0 is the outside.
- One floor material per room: a `CONCRETE` floor that runs through two rooms needs two entries.
- Walls and furniture carry the number of their room as well.
- After adding, removing or sorting rooms, all numbers have to be set again.

Wrong or missing numbers show as: the room vanishes in first person or when jumping, street sound inside, rain in the room, objects of scripts are invisible.

Two more numbers sit in the same record. A **procedural id** other than 0 plants grass or stones on the surface: copied ground goes on growing through your floor until it is 0. **pedDensity** 0 means that nobody of the game walks there; pavements have 1 to 7.

A pillar or a pipe is better one capsule or cylinder than thirty triangles: cheaper, and nobody gets stuck on it (`fivemforge data bound-polygon-types`).

The game looks for the floor only 4 m below. In high halls, or for a camera under the roof, call `SetInteriorProbeLength(20.0)` on the client, and `SetInteriorProbeLength(0.0)` afterwards.

## Falling through

1. Is there a file at all? `fivemforge map info <resource>` lists collision with polygons and size.
2. Names: file name, `physicsDictionary` and `physicsDictionaries` are the same. `fivemforge map check` compares them.
3. `this_is_a_map 'yes'` in the manifest: a new `.ybn` is only registered with it.
4. Teleport too early: the floor does not exist until it is loaded. Freeze first, then wait.

```lua
-- client
---Puts the player somewhere without a fall through a floor that is not loaded yet.
---@param target vector4
local function teleport(target)
    local ped = PlayerPedId()
    FreezeEntityPosition(ped, true)
    SetEntityCoordsNoOffset(ped, target.x, target.y, target.z, false, false, false)
    SetEntityHeading(ped, target.w)

    local limit = GetGameTimer() + 5000
    repeat
        RequestCollisionAtCoord(target.x, target.y, target.z)
        Wait(50)
    until HasCollisionLoadedAroundEntity(ped) or GetGameTimer() > limit

    FreezeEntityPosition(ped, false)
end

RegisterNetEvent('abc_map:teleport', teleport)
```

5. A changed `.ybn` needs a reconnect. Restarting the resource keeps the old one.
6. Two resources stream the same `.ybn`: `fivemforge map merge <server>`.

## Invisible walls

Usually the building of the game is still there: its collision is in the `.ybn` of the area, not in the ymap you edited. Find the file in CodeWalker, remove the polygons, stream the edited `.ybn`. `CreateModelHide` hides the model of a prop and never touches ground collision.

## How much

A few hundred triangles are plenty for a prop. Of the game's interior collision files half are below 0.06 MB and nine in ten below 0.34 MB. The visible model is not the collision: skirting, handles and bolts only catch feet. Files above 32,767 vertices per mesh have to be split.
