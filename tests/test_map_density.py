"""map density: offline .ymap streamingExtents overlap analyzer for MapDataLoadedNode."""
import unittest

from support import Temp, run


def _ymap_xml(name: str, lo: tuple[float, float, float], hi: tuple[float, float, float], entities: int = 1) -> str:
    ent_block = "\n".join(
        f'  <Item type="CEntityDef"><archetypeName>prop_test_{i}</archetypeName><position x="0" y="0" z="0"/>'
        f'<rotation x="0" y="0" z="0" w="1"/><scaleXY value="1"/><scaleZ value="1"/><flags value="0"/>'
        f'<parentIndex value="-1"/><lodDist value="100"/><childLodDist value="0"/><lodLevel>LODTYPES_DEPTH_ORPHANHD</lodLevel>'
        f'<numChildren value="0"/><priorityLevel>PRI_REQUIRED</priorityLevel><extensions/><ambientOcclusionMultiplier value="255"/>'
        f'<artificialAmbientOcclusion value="255"/><tintValue value="0"/></Item>'
        for i in range(entities)
    )
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<CMapData>\n'
        f' <name>{name}</name>\n'
        ' <parent/>\n'
        ' <flags value="0"/>\n'
        ' <contentFlags value="0"/>\n'
        f' <streamingExtentsMin x="{lo[0]}" y="{lo[1]}" z="{lo[2]}"/>\n'
        f' <streamingExtentsMax x="{hi[0]}" y="{hi[1]}" z="{hi[2]}"/>\n'
        f' <entitiesExtentsMin x="{lo[0]}" y="{lo[1]}" z="{lo[2]}"/>\n'
        f' <entitiesExtentsMax x="{hi[0]}" y="{hi[1]}" z="{hi[2]}"/>\n'
        ' <entities>\n'
        f'{ent_block}\n'
        ' </entities>\n'
        ' <containerLods/><boxOccluders/><occludeModels/><physicsDictionaries/><instancedData/><timeCycleModifiers/><carGenerators/><LODLightsSOA/><DistantLODLightsSOA/><block/>\n'
        '</CMapData>\n'
    )


class MapDensity(Temp):
    def test_hotspot_oversized_and_near_filter(self):
        self.resource("resources/pack_a", {
            "stream/a1.ymap.xml": _ymap_xml("a1", (-50, -50, -10), (50, 50, 50), 2),
            "stream/a2.ymap.xml": _ymap_xml("a2", (-40, -40, -10), (40, 40, 50), 1),
        })
        self.resource("resources/pack_b", {
            "stream/b1.ymap.xml": _ymap_xml("b1", (-60, -60, -10), (60, 60, 50), 1),
            "stream/huge.ymap.xml": _ymap_xml("huge", (-800, -800, -50), (800, 800, 200), 1),
            "stream/far.ymap.xml": _ymap_xml("far", (2000, 2000, 0), (2100, 2100, 50), 1),
        })

        # Whole-server hotspot scan
        all_r = run("map", "density", self.dir / "resources", code=0)
        self.assertEqual(all_r["total_custom_ymaps"], 5)
        self.assertEqual(all_r["peak_loaded_ymaps"], 4)
        self.assertEqual(all_r["hotspots"][0]["loaded_ymaps"], 4)
        self.assertIn("pack_a", all_r["hotspots"][0]["resources"])
        self.assertIn("pack_b", all_r["hotspots"][0]["resources"])
        self.assertEqual(len(all_r["oversized_extents"]), 1)
        self.assertIn("huge.ymap.xml", all_r["oversized_extents"][0]["file"])
        self.assertIn("MapDataLoadedNode", all_r["pool_note"])

        # Point filter near the distant map
        near_r = run("map", "density", self.dir / "resources", "--near", "2050", "2050", "--radius", "10", code=0)
        self.assertEqual(near_r["loaded_ymaps"], 1)
        self.assertEqual(near_r["by_resource"], {"pack_b": 1})


if __name__ == "__main__":
    unittest.main()
