"""Whole-interior MLO door extraction (`map doors`): rotation, labels, entity sets, double-door pairing."""
import json
import sys
import unittest
from pathlib import Path

from support import ROOT, Temp, run

sys.path.insert(0, str(ROOT / "src"))
from fivemforge.maps import geo, meta  # noqa: E402


def _build_mlo_fixture(root: Path) -> Path:
    """Create a minimal XML .ytyp + .ymap with a 90-degree-rotated MLO instance."""
    res = root / "mlo_doors"
    stream = res / "stream"
    stream.mkdir(parents=True)
    (res / "fxmanifest.lua").write_text("fx_version 'cerulean'\ngame 'gta5'\nthis_is_a_map 'yes'\n", encoding="utf-8")

    # Door leaf archetype: hinge at local x=0, blade runs +x from 0.0 to 1.0, thin in y.
    door_arch = meta.new(
        "CBaseArchetypeDef",
        name="custom_leaf",
        specialAttribute=7,
        bbMin=(0.0, -0.05, 0.0),
        bbMax=(1.0, 0.05, 2.2),
        bsCentre=(0.5, 0.0, 1.1),
        bsRadius=1.2,
        assetName="custom_leaf",
    )
    shutter_arch = meta.new(
        "CBaseArchetypeDef",
        name="garage_roll",
        specialAttribute=6,
        bbMin=(-1.5, -0.1, 0.0),
        bbMax=(1.5, 0.1, 3.0),
        bsCentre=(0.0, 0.0, 1.5),
        bsRadius=2.2,
        assetName="garage_roll",
    )
    named_door_arch = meta.new(
        "CBaseArchetypeDef",
        name="office_door_01",
        specialAttribute=0,
        bbMin=(0.0, -0.05, 0.0),
        bbMax=(0.9, 0.05, 2.1),
        bsCentre=(0.45, 0.0, 1.05),
        bsRadius=1.1,
        assetName="office_door_01",
    )
    chair_arch = meta.new(
        "CBaseArchetypeDef",
        name="lobby_chair",
        specialAttribute=0,
        bbMin=(-0.4, -0.4, 0.0),
        bbMax=(0.4, 0.4, 0.9),
        bsCentre=(0.0, 0.0, 0.45),
        bsRadius=0.7,
        assetName="lobby_chair",
    )

    q0 = meta.new("CEntityDef", archetypeName="custom_leaf", position=(0.0, 0.0, 0.0), rotation=geo.stored(geo.from_euler(0, 0, 0)))
    # Opposite heading (180 deg) placed at x=2.04 -> its free edge is at x=1.04 (0.04 m from leaf A's edge at x=1.0)
    q1 = meta.new("CEntityDef", archetypeName="custom_leaf", position=(2.04, 0.0, 0.0), rotation=geo.stored(geo.from_euler(0, 0, 180)))
    # Negative control: gap 0.5 m (> 0.2 m) stays single
    q2 = meta.new("CEntityDef", archetypeName="custom_leaf", position=(5.0, 0.0, 0.0), rotation=geo.stored(geo.from_euler(0, 0, 0)))
    q3 = meta.new("CEntityDef", archetypeName="custom_leaf", position=(7.5, 0.0, 0.0), rotation=geo.stored(geo.from_euler(0, 0, 180)))
    # Negative control: same heading (0 deg) stays single even with touching edges
    q4 = meta.new("CEntityDef", archetypeName="office_door_01", position=(0.0, 5.0, 0.0), rotation=geo.stored(geo.from_euler(0, 0, 0)))
    q5 = meta.new("CEntityDef", archetypeName="office_door_01", position=(1.8, 5.0, 0.0), rotation=geo.stored(geo.from_euler(0, 0, 0)))
    # Shutter (specialAttribute 6)
    q6 = meta.new("CEntityDef", archetypeName="garage_roll", position=(10.0, 0.0, 0.0), rotation=geo.stored(geo.from_euler(0, 0, 0)))
    # Non-door prop (ignored)
    q7 = meta.new("CEntityDef", archetypeName="lobby_chair", position=(3.0, 3.0, 0.0), rotation=geo.stored(geo.from_euler(0, 0, 0)))

    # Two overlapping entity sets occupying the exact same coords (must NOT pair across sets)
    es_a = meta.new(
        "CMloEntitySet",
        name="design_a",
        locations=[1],
        entities=[meta.new("CEntityDef", archetypeName="custom_leaf", position=(0.0, -5.0, 0.0), rotation=geo.stored(geo.from_euler(0, 0, 0)))],
    )
    es_b = meta.new(
        "CMloEntitySet",
        name="design_b",
        locations=[1],
        entities=[meta.new("CEntityDef", archetypeName="custom_leaf", position=(2.0, -5.0, 0.0), rotation=geo.stored(geo.from_euler(0, 0, 180)))],
    )

    rooms = [
        meta.new("CMloRoomDef", name="limbo", bbMin=(-20, -20, -5), bbMax=(20, 20, 10)),
        meta.new("CMloRoomDef", name="lobby", bbMin=(-10, -10, 0), bbMax=(15, 10, 5), attachedObjects=[4, 5, 6, 7]),
    ]
    portals = [
        meta.new(
            "CMloPortalDef",
            roomFrom=0,
            roomTo=1,
            corners=[(-1, 0, 0), (3, 0, 0), (3, 0, 3), (-1, 0, 3)],
            attachedObjects=[0, 1],
        ),
    ]
    mlo = meta.new(
        "CMloArchetypeDef",
        name="test_hall",
        entities=[q0, q1, q2, q3, q4, q5, q6, q7],
        rooms=rooms,
        portals=portals,
        entitySets=[es_a, es_b],
    )
    ytyp = meta.new("CMapTypes", name="test_hall", archetypes=[door_arch, shutter_arch, named_door_arch, chair_arch, mlo])
    (stream / "test_hall.ytyp").write_text(meta.to_xml(ytyp), encoding="utf-8")

    # Rotate MLO 90 deg CCW around Z at world (100, 200, 30): local (x, y, z) -> (100 - y, 200 + x, 30 + z)
    inst = meta.new(
        "CMloInstanceDef",
        archetypeName="test_hall",
        position=(100.0, 200.0, 30.0),
        rotation=geo.stored(geo.from_euler(0, 0, 90), mlo=True),
        defaultEntitySets=["design_a"],
    )
    ymap = meta.new("CMapData", name="test_hall", entities=[inst])
    (stream / "test_hall.ymap").write_text(meta.to_xml(ymap), encoding="utf-8")
    return res


class MapDoors(Temp):
    def test_extract_rotation_labels_sets_and_double_pairs(self):
        res = _build_mlo_fixture(self.dir)
        out = run("map", "doors", res, "--full", code=0)
        self.assertEqual(out["interior"], "test_hall")
        self.assertTrue(out["placed"])
        # 7 base doors + 2 entity-set doors = 9 door entities (chair ignored)
        self.assertEqual(out["door_entities"], 9)
        # Only q0+q1 pair into 1 double door; q2/q3 (gap 0.5), q4/q5 (same heading), q6 (shutter), es_a, es_b stay single
        self.assertEqual(out["double"], 1)
        self.assertEqual(out["single"], 7)

        dbl = next(x for x in out["locks"] if x["double"])
        self.assertEqual(dbl["label"], "outside <-> lobby")
        self.assertLessEqual(dbl["gap_m"], 0.2)
        # World coords rotated 90 deg CCW around (100, 200, 30): midpoint local (1.02, 0, 0) -> (100.0, 201.02, 30.0)
        self.assertAlmostEqual(dbl["coords"][0], 100.0, places=2)
        self.assertAlmostEqual(dbl["coords"][1], 201.02, places=2)
        self.assertAlmostEqual(dbl["coords"][2], 30.0, places=2)

        shutter = next(x for x in out["locks"] if x["kind"] == "shutter")
        self.assertFalse(shutter["double"])
        self.assertAlmostEqual(shutter["coords"][1], 210.0, places=2)

        # Entity set filtering keeps design_a and design_b separate
        only_a = run("map", "doors", res, "--set", "design_a", "--full", code=0)
        self.assertEqual(only_a["door_entities"], 8)
        self.assertEqual(only_a["entity_sets"]["design_a"]["included"], True)
        self.assertEqual(only_a["entity_sets"]["design_b"]["included"], False)

        # Write JSON and Lua outputs
        jout = self.dir / "doors.json"
        lout = self.dir / "door_catalog.lua"
        run("map", "doors", res, "--out", jout, code=0)
        run("map", "doors", res, "--out", lout, code=0)
        loaded = json.loads(jout.read_text(encoding="utf-8"))
        self.assertEqual(loaded["locks_total"], 8)
        lua_text = lout.read_text(encoding="utf-8")
        self.assertIn("DoorCatalog = {", lua_text)
        self.assertIn("double = true", lua_text)


if __name__ == "__main__":
    unittest.main()
