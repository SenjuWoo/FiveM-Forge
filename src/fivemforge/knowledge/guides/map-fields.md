---
title: Fields of map files
summary: What the numbers in a ymap, ytyp and MLO mean - far models, extents, parked cars, rooms, lamps seen from far, grass
group: maps
keywords: ymap fields, ytyp fields, lodLevel, parentIndex, numChildren, childLodDist, slod, streamingExtents, priorityLevel, tintValue, car generator, orientX, exteriorVisibiltyDepth, numExitPortals, defaultEntitySets, lodlights, procedural id, pedDensity, occluder, _manifest.ymf, codewalker, archetype extension, ladder
---
## When you need this

`fivemforge map build`, `map mlo` and `map edit` set these fields for you. Read on when you change a file by hand (`fivemforge asset xml <file> --out <folder>`), or when something vanishes, glows or stands there twice. After every change: `fivemforge map check <resource>`.

| You see | Field |
|---|---|
| near model and far model at the same time, or neither | far models |
| the map appears only when you stand in it, or is loaded from kilometres away | extents |
| a lamp glows in the air where you removed one | lamps seen from far |
| things behind a building vanish | occluders |
| grass grows through your floor | ground |

What only names from the file formats tell is marked "read": it was read in the source of CodeWalker, not tried in the game.

## An entity: one placed thing

| Field | Meaning | Usual |
|---|---|---|
| `lodDist` | drawn up to this distance; 0 or less takes the number of the archetype | -1 |
| `priorityLevel` | 0 always there; 1, 2, 3: the game may leave it out to save memory | 0 for all that a script, a door or a player depends on |
| `ambientOcclusionMultiplier`, `artificialAmbientOcclusion` | 0 to 255, how much daylight and lamp light around it reaches it | 255 |
| `tintValue` | row of the colour palette of the model; does nothing without a tint shader | 0 |
| `flags` | `fivemforge data entity-flags` | |

## Far models

A far model is an entity too. Near and far ones know each other by numbers (read):

| Field | Meaning |
|---|---|
| `lodLevel` | `HD`: near model that has a far one; `ORPHANHD`: near model without; `LOD`, `SLOD1` to `SLOD4`: far ones, each coarser |
| `parentIndex` | place of the far model in the list of entities, in the same file or in the parent file (flag 8); -1 for none |
| `numChildren` | on the far model: how many near ones it stands for. The true number |
| `childLodDist` | on the far model: from here on the near ones take over; the same as their `lodDist` |

- One near model taken away: lower `numChildren` by one, or the far model never goes and you see both.
- The far model taken away: `parentIndex` -1 and `ORPHANHD` for all that named it.
- An entity deleted from the list: all numbers behind it move by one. Better move a thing 200 m below the ground than delete it.

## Extents

`entitiesExtents` is the box around everything in the file. `streamingExtents` is that box made larger by the drawing distance: the file is loaded while the camera is inside. Both are old as soon as something was moved or a `lodDist` grew. `map build` and `map edit` calculate them; never write "a big one to be safe": files loaded at one place are counted (`fivemforge data pools MapDataLoadedNode`).

## Rooms and openings of an MLO

| Field | Meaning | Mistake |
|---|---|---|
| room `portalCount` | openings that touch the room | wrong number: black room, or a crash on entering |
| room `bbMin`, `bbMax` | its box | a thing outside of it vanishes at some angles |
| room `exteriorVisibiltyDepth` | how many openings deep the street is still drawn, -1 = normal | 0 in a room with windows: no street. The spelling is the game's |
| room `timecycleName`, `blend` | light of the room, and how fast it comes | |
| portal `opacity` | 0 see-through, higher is dimmer | |
| portal `attachedObjects` | doors and panes in the opening | a door listed in a room: gone when that room is not drawn |
| placement `numExitPortals` | openings to the outside | wrong: from the street the inside is invisible, or the other way round |
| placement `defaultEntitySets` | furniture sets that are on for everybody from the start | |

## Parked cars

`CCarGen` in a ymap. The direction is not a heading but an arrow on the ground: for heading `h` it is `orientX = -sin(h) * 5`, `orientY = cos(h) * 5`. `carModel` empty: `popGroup` or the zone chooses. `bodyColorRemap1` to `4` and `livery`: -1 is chance. Flags: `fivemforge data car-generator-flags`.

## Lamps seen from far

The lamps in a model are drawn only near it. From far away the game draws points from `lodlights*.ymap` and `distlodlights*.ymap`, made once from the lamps of the city. A lamp you removed glows on, one you added is dark from a distance. Change the file of that area in CodeWalker, or live with it.

## Ground

- **Grass through the floor**: the material of a collision has a procedural id, and the game plants on it. Set it to 0 on those polygons (CodeWalker, "Procedural ID"), or lay your own floor over it.
- **Nobody walks on your square**: `pedDensity` of the material is 0. 1 to 7 is what pavements of the game have.
- **Occluder**: a hidden box in a building of the game says "nothing behind me has to be drawn". Take the building away and the box stays. `fivemforge vanilla building <x> <y>` names the file. To prove it, call `DisableOcclusionThisFrame()` every frame on one client: the flicker stops. Never ship that call.

## More that a model can do

Extensions in the ytyp give a model a behaviour: a ladder that can be climbed, a bench people sit on, steam, a door, a sound. `fivemforge data archetype-extensions` lists them. A bench copied without its extension stays empty; a ladder without one is only a picture.

## _manifest.ymf

It says which file needs which. FiveM loads every ytyp named with `data_file 'DLC_ITYP_REQUEST'` and repairs a missing dependency itself. You need the file only for sharp textures (`+hi`) and for map parts that exist at certain hours or weathers.
