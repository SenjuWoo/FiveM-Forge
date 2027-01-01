---
title: Game files: look inside, change, check
summary: ydr, yft, ytd, ytyp, rpf - look inside, change one safely, what a model must have, why it shows wrong
group: assets
keywords: ydr, yft, ydd, ytd, ybn, ytyp, ymap, ycd, awc, rpf, rsc7, codewalker, openiv, sollumz, blender, xml, model, asset, invisible model, lod, vertex colour, collision, extract, dlc.rpf
---
Everything here works without the game: `asset info` measures, `asset check` judges, `asset view` renders pictures that you must open. None of it proves that a file loads in the game; say so when you hand it over.

## Which file holds what

| File | Holds | Made with |
|---|---|---|
| `.ytd` | textures | `texture make`, `texture set` |
| `.ydr` | one model with materials; its textures and collision may be inside | `map prop`, `weapon new`, Sollumz |
| `.ydd` | several models: clothing, LOD groups | `clothing model`, Sollumz |
| `.yft` | a model with physics parts: vehicles, breakable props | `vehicle new`, Sollumz |
| `.ybn` | collision of a map or interior | `map mlo`, Sollumz |
| `.ytyp` | archetypes: name, size, draw distance, dictionaries of each model; interiors with rooms | `map prop`, `map mlo` |
| `.ymap` | what stands where | `map build` |
| `.ycd` | animations | `anim make`, `anim edit`, `anim convert`, `prop`, Sollumz |
| `.awc`, `.rel` | sounds | `audio sounds` |
| `_manifest.ymf` | which ytyp a ymap needs | written by the map commands |
| `.rpf` | an archive of the above; FiveM cannot stream it | `asset rpf extract` |

`.ytd .ydr .ydd .yft .ypt` differ between Legacy and Enhanced: `fivemforge guide enhanced-assets`. The rest is the same on both.

## Look first

1. `fivemforge asset info <file or resource>`: memory, textures with format and size, materials, triangles per LOD, bones, collision, archetypes, rooms.
2. `fivemforge asset check <resource>`: missing models and textures, damaged geometry, wrong boxes, wrong or heavy textures, each with its fix.
3. `fivemforge asset view <file>`: one picture with views from all sides, wireframe, collision in orange, every LOD. A `.ytyp` with an interior gives a plan and views from inside the rooms.

`hash_1A2B3C4D` stands for a name nobody wrote down: the file stores only the hash. The commands know the names of the game and of the files around.

## Change a file

- Textures: `fivemforge texture set <file> <pictures>`, no detour through XML.
- Anything else: `fivemforge asset xml <file> --out <folder>`, edit the XML, `fivemforge asset bin <file>.xml --out <file>`. The result is read back and compared: a misspelt field is an error and nothing is written. `--allow <field>` lets one go on purpose.
- Keep the XML name as it is (`crate.ydr.xml`): the middle part says what it becomes. Its textures lie in a folder `crate` next to it.
- Shapes: the next section. Do not edit vertices in XML.
- Files written without their `RSC7` header: `fivemforge asset repack <files> --out <folder>` writes each as `<folder>/<name>`; a folder input keeps its subfolders. Two inputs with the same name keep their folders so neither overwrites the other. `--force` without `--out` rewrites them in place.
- A `.ydd` or `.ytd` whose list is not sorted by hash, so that the game misses models or textures in it: `check`, `asset check` and `ped check` name it, `asset repack` sorts it and changes nothing else.
- Work on a copy, always from the first source. Collision loses a little precision at every round.

## Edit a model in a 3D program

```bash
fivemforge asset export stream/crate.ydr --as blend --out edit
# change edit/crate.blend, save it
fivemforge asset import edit --out crate_new.ydr
```

- `--as glb` (default), `blend`, `fbx` or `obj`. `obj` has no bones or weights: they are kept from the original where the points are the same.
- The folder also holds the pictures and a file with what a 3D program cannot store: shaders, boxes, flags, levels. Leave it there.
- Keep the names of materials and bones; that is how the forge finds them again. New faces take the material they are given.
- The levels for a distance are made anew from the changed model; `--keep-levels` leaves them, `--lods` exports them to change by hand.
- Without a 3D program: `fivemforge asset change crate.ydr --scale 1.5 --out crate_big.ydr`; also `--size-m`, `--grow` (millimetres, against skin that pokes through), `--move`, `--turn`, `--mirror`, `--remove <part>`, `--only <part>`.
- The `.ytyp` of a resource holds the size of each model a second time. Written into the resource (`--out <resource>/stream/<file> --force`), the forge changes it there too and keeps the old one in `.forge/before`.

## Place or attach a prop by arithmetic

`fivemforge asset info <file>` gives `bounds_m` (`min`, `max`, `centre`, `size_m` in metres) on each model, collision and archetype, and `axes` with the GTA V local frame (`+Y` front and length, `+X` right side, `+Z` up; `[0,0,0]` is the model origin used by offsets and attachment), the measured `longest_axis`, `middle_axis`, `shortest_axis`, `top_face` (`+Z`) and `wheel_sides` (`-X` left, `+X` right). `collision.part_boxes` lists each collision part's own `centre`, `size_m`, `min` and `max` (up to 128 parts, listed up to `--limit`).

Use these instead of guessing in game: compute the offset from `bounds_m.centre` to the point you want on the ped bone, and rotate around the model origin. A vehicle has its front at max Y, its wheels left and right on X and its top at max Z. A weapon points along `+X`. If the measured axes disagree, the model was made differently. A box does not say which end of a prop is the front: look at `asset view`, or try it in the game once, then reuse the arithmetic.

## Take files out of an archive

`fivemforge asset rpf list dlc.rpf`, then `fivemforge asset rpf extract dlc.rpf --match "*.yft|*.ytd|*.meta" --out unpacked`. Archives inside the archive are opened too; `--xml` adds readable copies.

A car or map for single player comes as `dlc.rpf`: its models go into `stream/`, its metas into `files {}` with a `data_file` line each. Archives of the game are encrypted: they open with the keys of the GTA V Legacy on this PC, which is found by itself in the libraries of Steam, the Rockstar Launcher and Epic (else `fivemforge config gta=<folder of the game>`). Archives locked by their author stay closed.

## What a model must have

| Thing | Rule |
|---|---|
| Scale and axes | metres, Z up, vehicles and peds look towards +Y; transforms applied before export |
| Normals | outwards. The game hides back faces: a wrong side is a hole |
| Vertex colours | one layer, `Colour0`; every model of the game has it, its light depends on it |
| Materials | a shader of the game (`default.sps`, `normal_spec.sps`, `vehicle_paint1.sps` ...), one draw call each. Half of the game's props have at most two, nine of ten at most six |
| Triangles | props: half below 620, nine of ten below 7,000. Interior models: nine of ten below 6,000 |
| LODs | each next one about a third of the triangles; a prop of a few hundred triangles needs none |
| Collision | embedded in the `.ydr`, or a `.ybn` named in the ytyp. Simple shapes, a material and type flags on each. In an interior the shell's `.ybn` holds the room numbers |
| Name | the same in the file, inside the model and in the ytyp; lower case, own prefix, unique on the server |
| ytyp | needed for a new prop: its box must enclose the mesh, `lodDist` says how far it is drawn |

By hand in Sollumz: a drawable with its models, a bound composite below it, *Embedded* ticked on the textures, archetype from selection, export. It writes problems to its own log only: run `asset check` on what comes out.

## It shows wrong

| Seen | Cause | Do |
|---|---|---|
| nothing at all | no ytyp, or not requested in the manifest; model missing | `fivemforge check <resource>`, `asset check` |
| nothing on Enhanced, fine on Legacy | not converted, or by a tool that lost the vertices | `asset convert --to enhanced`, then `asset info` on both files |
| holes, see-through from one side | normals point inwards | flip them in Blender, export again |
| black or white surface | texture missing, name differs, or stored as sRGB | `asset check` names it; `texture set` |
| disappears at the edge of the screen | box in the ytyp smaller than the mesh | recalculate the archetype's extents |
| disappears a few metres away | `lodDist` too small | raise it |
| flickers or sparkles far away | texture without mips; two surfaces in one place | `asset optimize`; move one |
| players walk through | no collision, or its parts have no type flags | `asset view` shows the collision in orange |
| textures blurred after a while | too much memory on the server | `fivemforge check <server>`, `guide streaming` |
| crash when it appears | damaged file, wrong edition, too large | `asset check`; `guide streaming#what-the-client-says` |

## Files that cannot be read

- `escrowed`: only the author's open version can be changed or converted.
- `Git LFS pointer`: about 130 bytes of text; run `git lfs pull` or download the release.
- `RDR2` or `RSC8`: made for Red Dead Redemption 2.
- Encrypted audio copied out of the game plays, its content stays unseen.
