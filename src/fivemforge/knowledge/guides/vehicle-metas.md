---
title: The metas of a vehicle
summary: What vehicles, handling, carvariations, carcols and vehiclelayouts hold, how they point to each other, the fields that decide something, tuning parts and extras
group: vehicles
keywords: vehicles.meta, handling.meta, carvariations.meta, carcols.meta, vehiclelayouts.meta, data_file, modelName, txdName, handlingId, gameName, layout, audioNameHash, txdRelationships, mod kit, tuning parts, extras, colours, plates, lodDistances, HDTextureDist
---
`vehicle new` writes these files and `check` reads them. This page is for changing them by hand.

```lua
files { 'data/*.meta' }
data_file 'HANDLING_FILE' 'data/handling.meta'
data_file 'VEHICLE_METADATA_FILE' 'data/vehicles.meta'
data_file 'CARCOLS_FILE' 'data/carcols.meta'
data_file 'VEHICLE_VARIATION_FILE' 'data/carvariations.meta'
data_file 'VEHICLE_LAYOUTS_FILE' 'data/vehiclelayouts.meta'
```

Write the types in capitals: Enhanced ignores a type in other letters. Single-player leftovers such as `content.xml`, `setup2.xml` and `dlctext.meta` do nothing here.

| In | Field | Points to |
|---|---|---|
| vehicles | `modelName` | `<name>.yft`, `<name>_hi.yft`, and the entry in carvariations |
| vehicles | `txdName` | `<name>.ytd` |
| vehicles | `handlingId` | `handlingName` in handling.meta |
| vehicles | `gameName`, `vehicleMakeName` | texts: `AddTextEntry('KEY', 'Name')`. Keys up to 11 letters |
| vehicles | `layout` | an entry of the game or of vehiclelayouts.meta |
| vehicles | `audioNameHash` | a game car or a sound resource; empty means the model name |
| vehicles, `txdRelationships` | `parent`, `child` | a second place to look for textures, for example `vehshare` or the interior of the car it was made from |
| carvariations | `kits` | `kitName` in carcols, or `0_default_modkit` |
| carvariations | `sirenSettings`, `lightSettings` | ids in carcols |

An unknown field or a misspelled flag is ignored without a message. `fivemforge check` compares every field, number and flag with the format of the game.

## vehicles.meta

Copy the entry of a similar car, `vehicle new --like` does. Then these matter:

| Field | Meaning |
|---|---|
| `type`, `vehicleClass` | must fit the layout: a bike layout on a car lets nobody in |
| `flags` | names separated by spaces: `fivemforge data vehicle-flags` |
| `lodDistances` | six growing numbers, metres at which the detail drops. The game's sultan has 15 30 50 100 500 500 |
| `HDTextureDist` | up to this distance `_hi.yft` is used; 5 is normal |
| `wheelScale`, `wheelScaleRear` | size of tuning wheels: about 0.76 x the radius of the tyre in the model |
| `defaultBodyHealth` | 1000 |
| `diffuseTint` | colour of the windows, `0xAARRGGBB` |
| `dirtLevelMin`, `dirtLevelMax` | 0 to 1 |
| `frequency`, `maxNum`, `swankness` | traffic only |
| `plateType` | which plates exist: front, back, both, none |

`PovCameraOffset` and its relatives move the first-person view. Change them only after the seat in the model is right.

## carvariations.meta

`colors` lists combinations; each has `indices` with six numbers: primary, secondary, pearlescent, wheel, interior, dashboard. Numbers: `fivemforge data vehicle-colours`. Without an entry the car has one colour and no upgrades.

`plateProbabilities` picks the plate style. `liveries` can stay false: texture liveries work through `FLAG_HAS_LIVERY`, see `fivemforge guide sirens-liveries`.

## Tuning parts

A part is its own `.yft` in `stream/`, listed in a kit of carcols.meta:

```xml
<Item>
  <kitName>2040_viper_modkit</kitName>
  <id value="2040" />
  <kitType>MKT_SPECIAL</kitType>
  <visibleMods>
    <Item>
      <modelName>viper_spoiler_1</modelName>
      <modShopLabel>VIPER_SPL1</modShopLabel>
      <linkedModels />
      <turnOffBones />
      <type>VMT_SPOILER</type>
      <bone>boot</bone>
      <collisionBone>boot</collisionBone>
      <cameraPos>VMCP_REAR</cameraPos>
      <audioApply value="1.000000" />
      <weight value="5" />
      <turnOffExtra value="false" />
      <disableBonnetCamera value="false" />
      <allowBonnetSlide value="true" />
    </Item>
  </visibleMods>
</Item>
```

- The mesh is modelled around `bone`: the bone is its origin.
- `turnOffBones` hides what the part replaces, for example `<Item>bumper_f</Item>`.
- `modShopLabel` needs a text: `AddTextEntry('VIPER_SPL1', 'Carbon wing')`.
- Engine, brakes, gearbox, suspension and armour are `statMods` without a model. `fivemforge data mod-kits` shows kits of the game.
- carvariations names the kit; the id must be free on the whole server: `fivemforge vehicle ids resources`.
- In Lua call `SetVehicleModKit(vehicle, 0)` first. The numbers of `SetVehicleMod` are not those of the file: `fivemforge data vehicle-mods`.

The forge carries parts along when it converts, merges and splits cars. It does not make part models from a mesh: build them in Blender with Sollumz as a fragment with one bone, or take them from a car that has them.

A crash with `mod fragment crash triggered` in the client log names the broken part.

## Extras

Parts of the main model that a script switches: bones `extra_1` to `extra_9`, `extra_ten`, `extra_11`, `extra_12`. Number ten is written out in every car of the game, so write it out too. Name an object of your mesh `extra_1` and `vehicle new` makes the bone.

`SetVehicleExtra(vehicle, 1, false)` shows it, `true` hides it. `DoesExtraExist(vehicle, 1)` tells whether it is there. `extraIncludes` in vehicles.meta ties extras together, `requiredExtras` keeps some always on.

## vehiclelayouts.meta

Seats, doors and the way people get in. Use a layout of the game: `LAYOUT_STANDARD` for four seats, `LAYOUT_LOW` for a sports car; `fivemforge data vehicles <name>` tells which one a car has. Write this file only when no layout fits, and put only your own entries in it. A whole copy of the game's file replaces every layout on the server with an old version and breaks newer cars.
