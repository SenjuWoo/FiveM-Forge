---
title: Traffic and pedestrians
summary: Add-on cars in traffic, other cars and peds per zone and hour, places where people sit or smoke
group: maps
keywords: population, popgroups, popcycle, zonebind, popzone, sp_manifest, scenario points, ambient, traffic, npc cars, pedestrians, addon cars in traffic, density, gang zones, OverridePopGroups, DLC_POP_GROUPS, POPSCHED_FILE
---
## Pick the smallest tool

| You want | Use | Files of the game |
|---|---|---|
| Less or no traffic and peds | the density natives or `onesync_population`: `fivemforge guide world` | no |
| One car or ped model never by itself | `SetVehicleModelIsSuppressed`, `SetPedModelIsSuppressed` | no |
| No parked cars in an area | `SetAllVehicleGeneratorsActiveInArea` | no |
| No police cars, no joggers | `SetScenarioTypeEnabled(name, false)`; names: `fivemforge data scenarios` | no |
| A parked car at a fixed spot | `fivemforge new map`: `cars` in map.json, `fivemforge guide maps` | no |
| Your add-on car out of traffic | `FLAG_DONT_SPAWN_AS_AMBIENT` in its vehicles.meta | no |
| Add-on cars or peds in traffic, a model out of every group | `population.json`: `vehicles`, `peds` | popgroups |
| Other numbers or groups for one zone and hour | `population.json`: `schedules`, `zones` | popcycle, zonebind |
| New places where somebody sits, smokes or parks | `population.json`: `points` | scenario region, sp_manifest |

`fivemforge new population abc_traffic` gives a resource with all of it: `config.lua` for the rows without files, `population.json` for the rest.

## How the files hang together

A zone (`DAVIS`) uses a schedule, one for story mode and one for online. A schedule has 12 rows, one per two hours from midnight on: how many peds, cars and parked cars, and which groups with how many percent. A group is a list of models.

FiveM is online, so the schedules that count are called `NET_...`, and they use the vehicle groups that end in `_mp`. Schedules called like a zone (`DAVIS`) belong to the story mode: changing them does nothing. One online schedule serves many zones; `fivemforge population info DAVIS` lists them, with the numbers per hour and the text for `population.json` that changes Davis alone.

```json
{
  "vehicles": { "add": { "veh_rich": ["my_car", "my_car"] }, "remove": ["rumpo"] },
  "schedules": { "ABC_DAVIS": { "from": "NET_DOWN_TOWN", "cars": "60%", "groups": { "veh_poor": 60 } } },
  "zones": { "DAVIS": "ABC_DAVIS" },
  "points": [ { "type": "WORLD_HUMAN_SMOKING", "at": [100.5, -1700.2, 29.3, 270], "from": 8, "to": 22 } ]
}
```

- `vehicles`, `peds`: a name listed twice comes about twice as often (reported). `build` changes the `_mp` twin of a vehicle group too.
- `schedules`: `peds`, `scenario`, `cars`, `parked`, `police_cars`, `police_peds` take a number, a share such as `"60%"`, or 12 numbers. `groups` are percent; what you leave free is shared among the other groups. `from` makes a new schedule, without it an existing one changes for all its zones.
- `points`: hours of the game's clock. `"far": true` shows the point from further away.

## Build

`fivemforge population build <resource>` takes the files out of the installed GTA V Legacy (only read), changes copies, writes them into the resource with their manifest lines, and reads them back. Without the game on this PC: `--from <folder>` with `popgroups.ymt`, `popcycle.dat`, `zonebind.ymt`, `popzone.ipl` and `sp_manifest.ymt` from `update/update.rpf`.

The files belong to one build of the game. Set `sv_enforceGameBuild` to the `game_build` the answer names or a newer one, and build again after a game update. Do not take them from an old resource: that freezes traffic at the build of its author.

Afterwards players reconnect; a change of the groups alone needs only `ensure`.

## The two ways to load groups

`build` uses `OverridePopGroups('data/popgroups.xml')` in a client script, with the file listed under `file`. It replaces the whole list; `OverridePopGroups(nil)`, called when the resource stops, brings the game's list back. That is documented for Legacy; whether FiveM for GTAV Enhanced does the same is unknown: look at the traffic there before you rely on it.

`data_file 'DLC_POP_GROUPS' 'popgroups.ymt'` only adds: a model you removed from that file still drives around. In the XML every name must be plain text; a line with `hash_1A2B3C4D` in it is a model that does not exist.

## Hard numbers

| In the settings file of the game | |
|---|---|
| people the game makes and counts | 200 |
| moving cars around one player | 60 |
| parked cars | 100 |
| a car appears at most this far away, and goes beyond | 255 m, 311 m |

A density of 1.0 cannot go above them. Where many players stand together, each one's game makes only its share. More limits: `fivemforge data game-limits`.

## Traps

- **One sp_manifest.ymt per server.** It lists every scenario region of the map. With two map packs that bring one, one loses its points: merge them.
- **Scenario points are for Legacy only.** On Enhanced a resource with this data_file crashes everybody who joins (reported, open). Make the people with a script there: `fivemforge guide npcs`.
- The region file lies in `stream/` and not in `files`, or its points vanish. Renaming the resource breaks the manifest, which names it: build again.
- More than about 15 extra schedules crash (reported): let zones share one.
- An add-on model in traffic is streamed all the time by everybody. Take light ones: `fivemforge vehicle model <resource>`. Its resource starts before this one.
- Police in traffic needs `police_cars` above 0 and a living wanted system: `SetMaxWantedLevel(0)` or `SetCreateRandomCops(false)` keep them away (reported).
- A crash that names `CPopulationDataFileMounter` is a bad popcycle.dat: `fivemforge check <resource>` names the row.

What no tool here can show is how a street feels: count cars and look at the frame rate in the game at noon and at midnight.
