---
title: Props of your own
summary: A glb, fbx, obj or blend as a streamable prop: size, materials, LODs, collision, budget, and how a script uses it
group: maps
keywords: prop, custom prop, model, glb, gltf, fbx, obj, blender, ydr, ytyp, stream prop, object, sollumz, convert model, texture, lod, dynamic prop
runs: yes
---
`fivemforge map prop` turns a mesh into a `.ydr` with embedded textures and collision, a `.ytyp`, and the manifest lines. The files were read back and rendered; loading in the game was not tested.

```bash
fivemforge new prop abc_props
fivemforge map prop stall.glb --name abc_stall --height 2.4 --material WOOD_SOLID_MEDIUM --out abc_props
fivemforge map view abc_props --out pictures
```

## What it does with the file

| In the file | In the game |
|---|---|
| units and axes | metres, Z up. The front of a glTF (+Z) looks to -Y |
| origin | middle of the underside, so the prop stands where you place it. `--origin keep` leaves it |
| base colour, normal, roughness, metal | shaders `default`, `spec` or `normal_spec`; normal maps are turned to green-down, which the game uses |
| materials without a texture | one small palette, so ten plain materials cost one draw call |
| transparency | hard edges become a cutout, soft ones an alpha shader |
| emission | shines day and night: a surface that glows all over gets the shader `emissive`; letters or lamps in a picture become a layer of their own, 3 mm above the surface (`emissive_alpha`). In glTF an `emissiveTexture` needs `emissiveFactor` [1, 1, 1] |
| thin sheets (cloth, leaves, paper) | a second side, the game draws only the front of a triangle |
| too many triangles | reduced to `--triangles` (15,000) |
| objects named `UCX_*`, `*_col` | used as collision instead of a generated one |
| objects named `*_LOD1`, `*_LOD2` | used as lower detail levels |

Animations, skeletons and vertex paint on top of a texture are dropped. A file without units is a common trap: read `size` in the answer, then `--height 1.8` or `--scale 0.01`.

If a surface looks dented where it should bulge, its normal map was made for DirectX: add `--directx`.

## Collision

| `--collision` | Result |
|---|---|
| `auto` | a box when the shape is nearly one, hulls when it is solid, else a mesh of up to 400 triangles |
| `box`, `convex` | cheapest, and the only kinds that can move |
| `mesh` | exact, for props that never move and have holes people walk or shoot through |
| `none` | small things nobody touches |

`--material` decides the sound of steps and bullet marks: `fivemforge data collision-materials wood`. `--dynamic` makes a prop that can be pushed; it always gets hulls. More: `fivemforge guide collision`.

## Budget

The answer puts your numbers next to those of the game's 12,187 prop files.

| Of the game's props | half | nine in ten | 99 in 100 |
|---|---|---|---|
| triangles | 616 | 6,732 | 48,084 |
| draw calls (materials) | 2 | 6 | 30 |
| memory without a separate texture file | 0.22 MB | 1.37 MB | 6.85 MB |
| largest texture side | 512 | 1024 | 2048 |

A model holds up to four versions, from high to very low, each with a distance. After the last one, the last version is drawn until the `lodDist` of the ytyp: a prop with only one version and `lodDist` 300 costs all its triangles at 300 m. `fivemforge asset lod <file.ydr> --out <folder>` makes the others.

Textures weigh more than triangles: `--texture 512` for anything smaller than a person. A single prop may be heavy, one that stands a hundred times on the map may not.

## Using it

In a map: `{"model": "abc_stall", "at": [x, y, z]}` in `map.json`, see `fivemforge guide maps`. The ytyp has to be on the server, not in the same resource.

In a script, created by the server so that everybody sees the same one:

```lua
-- server
local STALL <const> = { model = `abc_stall`, coords = vec4(1720.0, 3290.0, 41.1, 15.0) }
local stall

CreateThread(function()
    local c = STALL.coords
    stall = CreateObjectNoOffset(STALL.model, c.x, c.y, c.z, true, true, false)

    SetEntityHeading(stall, c.w)
    FreezeEntityPosition(stall, true)
end)

AddEventHandler('onResourceStop', function(resource)
    if resource == GetCurrentResourceName() and stall and DoesEntityExist(stall) then DeleteEntity(stall) end
end)
```

Something that stands there for good belongs in a ymap: it costs no script and no network object.

## Props that break or swing

`map prop` makes solid things. A window that breaks or a sign that falls is a fragment (`.yft`); take one of the game: `fivemforge find "breakable window"`. In a fragment of your own, made in Blender with Sollumz, these numbers decide (read from the format, not tried here):

| Number | Meaning |
|---|---|
| `Strength` of a group | force that tears it off; -1 never |
| `MinDamageForce`, `DamageHealth` | hits above the first take from the second; at 0 the broken model appears |
| `LatchStrength` | force that opens a lid or door; -1 only a script |
| `GlassWindowIndex`, `GlassFlags` | this part is a pane of glass |
| `PristineMass`, `DamagedMass` | weight, whole and broken |
| `Damping...` | what stops it: near 0 it slides for ever |

At most 255 groups and 255 parts.

## It is invisible, or white, or falls

| You see | Look at |
|---|---|
| nothing, `IsModelInCdimage` is false | the ytyp is not requested in `fxmanifest.lua`, or the resource is not started |
| nothing at a distance | LOD distance: `--lod 200` |
| nothing inside an interior | the object has no room: `ForceRoomForEntity`, see `fivemforge guide interiors` |
| one side only | faces point inwards: recalculate normals in Blender |
| white or black | texture missing in the file: `textures` in the answer lists what was found |
| a sign does not glow | `materials` in the answer names the shader of every material: `(lit)` and `(glow)` shine |
| people walk through | `--collision none`, or a physics dictionary with another name: `fivemforge map check` |
| changes do not arrive | with a `.ytyp` a changed model needs a reconnect: `fivemforge guide reload` |
