---
title: Cayo Perico, roads and new land
summary: Switch the island on and off, why a new road has no traffic and no GPS, what your own land needs
group: maps
keywords: cayo perico, heist island, HeistIsland, SetIslandEnabled, island, new land, custom island, roads, path nodes, ynd, nodes, gps route, traffic on my road, water, ocean waves, terrain, minimap island
runs: yes
---
## Which way

| You want | Do |
|---|---|
| the island of the heist | the script below, game build 2189 or newer |
| island and city at the same time | a map resource that streams the island as a normal map; it costs everybody memory all the time |
| your own land | below: it is the biggest thing one can build |

## Cayo Perico

The island and the city are two states. Each client switches for itself when it comes near.

```lua
-- client
local CENTRE <const>, COME <const>, LEAVE <const> = vec3(4840.0, -5174.0, 0.0), 2000.0, 2300.0
local there = false

local function switch(on)
    there = on
    SetIslandEnabled('HeistIsland', on)              -- the map, and the far models of the city go
    SetAiGlobalPathNodesType(on and 1 or 0)          -- roads and GPS
    LoadGlobalWaterType(on and 1 or 0)               -- the sea around it
    SetScenarioGroupEnabled('Heist_Island_Peds', on)
    SetAudioFlag('PlayerOnDLCHeist4Island', on)      -- its echo and birds
    SetAmbientZoneListStatePersistent('AZL_DLC_Hei4_Island_Zones', on, true)
    SetAmbientZoneListStatePersistent('AZL_DLC_Hei4_Island_Disabled_Zones', not on, true)
    if on then SetDeepOceanScaler(0.0) else ResetDeepOceanScaler() end
end

CreateThread(function()
    while true do
        local away = #(GetEntityCoords(PlayerPedId()).xy - CENTRE.xy)
        if not there and away < COME then switch(true) elseif there and away > LEAVE then switch(false) end
        if there then SetUseIslandMap(true) end      -- the map in the corner, every frame
        Wait(there and 0 or 1000)
    end
end)

AddEventHandler('onResourceStop', function(name)
    if name == GetCurrentResourceName() and there then switch(false) end
end)
```

- Leave a gap between coming and leaving, as here, or it flickers at the edge.
- Giving the road nodes back while somebody stands on the island is reported to crash: stop this resource only when nobody is there.
- Teleport: switch first, wait two seconds, freeze the player, ask for the collision (`fivemforge guide collision#falling-through`), then let go.
- `bob74_ipl` does the same: never both.

To try in the game: fly there from the airport. The city has to vanish behind you, the island has to have ground, and the map in the corner has to show it.

## Roads: traffic and GPS

Cars of the game and the GPS line follow points in the files `nodes0.ynd` to `nodes1023.ynd`, one for each square of 512 m. A road you built has none: no traffic, no line, and NPC drivers go across the field.

- Real nodes: CodeWalker, the square in question, under its own name in `stream/`. One resource per square.
- Only a line: `StartGpsMultiRoute(6, false, true)`, `AddPointToGpsMultiRoute(x, y, z)` for each bend, `SetGpsMultiRouteRender(true)`, and `ClearGpsMultiRoute()` at the end.
- No traffic on a stretch: `SetRoadsInArea(x1, y1, z1, x2, y2, z2, false, false)` on every client.

`GetClosestVehicleNode` returns a point of the nearest known road, which may be far from yours.

## Your own land

In this order, each tried before the next begins:

1. A small piece, 200 x 200 m, with model and collision: `fivemforge map prop <mesh.glb> --out <resource> --collision mesh` for a first try. Collision in pieces: one geometry holds 32,767 corners.
2. A far model for each piece (`fivemforge guide map-fields#far-models`), or it stands in the sea like a cardboard box.
3. The sea: rectangles in `water.xml`. Below its level everything is under water, also a cellar.
4. Picture for the map: `fivemforge minimap picture`, then `minimap tiles`. Zones, blips and postal codes know nothing of new land.
5. Nodes for cars, a navmesh for people. Without them only players move there.

On Enhanced the server syncs only from -10,000 to 65,536 on both axes (`onesync_mapBoundsMinX` and its relatives): build inside of it.
