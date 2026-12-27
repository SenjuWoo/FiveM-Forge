"""Portal connectivity from the outside, independent of the geometry checks."""
from support import FIXTURES, Temp, needs, run

from fivemforge.maps import meta
from fivemforge.util import dumps


def interior(name, names, links):
    rooms = [meta.new("CMloRoomDef", name=n) for n in names]
    portals = [meta.new("CMloPortalDef", roomFrom=a, roomTo=b) for a, b in links]
    return meta.new("CMloArchetypeDef", name=name, rooms=rooms, portals=portals)


class Routes(Temp):
    def write_types(self, *items):
        return self.write("stream/demo.ytyp.xml", meta.to_xml(meta.new("CMapTypes", archetypes=list(items))))

    def test_cycle(self):
        path = self.write_types(interior("shop", ["limbo", "hall", "a", "b", "c", "alone"],
                                         [(1, 0), (2, 3), (3, 4), (4, 2)]))
        report = run("map", "routes", path, code=1)
        row = report["interiors"][0]
        self.assertEqual(row["disconnected"], [[2, 3, 4], [5]])
        self.assertEqual(row["reachable"], 1)
        self.assertEqual(row["rooms"][1]["portals"], [0])
        self.assertIsNone(row["rooms"][2]["portals"])
        self.assertIn("fix", report)

    def test_parallel_edges_and_shortcut(self):
        self.write_types(interior("club", ["limbo", "bar", "hall", "green", "stage"],
                                  [(1, 0), (1, 2), (2, 3), (1, 3), (3, 4), (4, 3)]),
                         interior("office", ["limbo", "desk"], [(1, 0)]))
        report = run("map", "routes", self.dir, code=0)
        self.assertEqual(report["interior_count"], 2)
        club = report["interiors"][0]
        self.assertEqual(club["rooms"][4]["portals"], [0, 3, 4])
        self.assertEqual(club["rooms"][4]["path"], [0, 1, 3, 4])
        self.assertEqual([(c["portal"], c["rooms_cut_off"]) for c in club["cuts"]], [(0, 4)])
        selected = run("map", "routes", self.dir, "--room", "STAGE", code=0)
        self.assertEqual(selected["interiors"][0]["rooms"], [club["rooms"][4]])
        self.assertEqual(selected["interior_count"], 1)
        office = run("map", "routes", self.dir, "--room", "1", "--interior", "office", code=0)
        self.assertEqual(office["interiors"][0]["rooms"][0]["name"], "desk")
        run("map", "routes", self.dir, "--room", "unknown", code=2)

    def test_bad_links_do_not_invent_exits(self):
        path = self.write_types(interior("shop", ["limbo", "hall"], [(1, 0), (1, 0), (1, -1), (0, 2), (1, 1)]))
        xml = path.read_text().replace('<roomTo value="0"/>', '', 1).replace('<roomTo value="0"/>', '<roomTo value="oops"/>')
        path.write_text(xml)
        row = run("map", "routes", path, code=1)["interiors"][0]
        self.assertEqual([link["portal"] for link in row["invalid"]], list(range(5)))
        self.assertEqual(row["reachable"], 0)
        self.assertEqual(row["disconnected"], [[1]])

    def test_missing_limbo(self):
        path = self.write_types(interior("shop", ["hall", "back"], [(1, 0)]), interior("empty", [], []))
        report = run("map", "routes", path, code=1)
        self.assertEqual(report["with_findings"], 2)
        for row in report["interiors"]:
            self.assertEqual(row["reachable"], 0)
            self.assertIn("limbo", row["error"])

    def test_input_and_help(self):
        run("map", "routes", code=2)
        for xml in ("<broken", "<CMapData/>", "<CMapTypes/>", "FXAP", "RSC7"):
            run("map", "routes", self.write("bad.ytyp.xml", xml), code=2)
        self.assertIn("routes", dumps(run("map", "routes", "--help", code=0)))

    def test_limits_and_deep_chain(self):
        n = 1300
        path = self.write_types(interior("long", ["limbo"] + [str(i) for i in range(1, n + 1)],
                                         [(i, i - 1) for i in range(1, n + 1)]))
        result = run("map", "routes", path, code=0)
        self.assertLess(len(dumps(result).encode()), 8000)
        self.assertTrue(result["truncated"])
        compact = run("map", "routes", path, "--room", str(n), code=0)
        self.assertLess(len(dumps(compact).encode()), 8000)
        self.assertEqual(compact["interiors"][0]["rooms"][0]["hops"], n)
        self.assertIn('--room "1300" --full', compact["next"])
        row = run("map", "routes", path, "--room", str(n), "--full", code=0)["interiors"][0]
        self.assertEqual(row["rooms"][0]["portals"], list(range(n)))
        self.assertEqual(row["cuts"][0]["rooms_cut_off"], n)
        self.assertEqual(row["cuts"][-1]["rooms_cut_off"], 1)

    def test_many_interiors(self):
        path = self.write_types(*(interior(f"shop{i}", ["limbo", "bar"], [(1, 0)]) for i in range(70)))
        compact = run("map", "routes", path, code=0)
        self.assertLess(len(dumps(compact).encode()), 8000)
        self.assertTrue(compact["truncated"])
        self.assertEqual(compact["interior_count"], 70)
        self.assertEqual(len(run("map", "routes", path, "--full", code=0)["interiors"]), 70)

    @needs("rage")
    def test_binary(self):
        from fivemforge import rage
        source = FIXTURES / "assets/abc_room.ytyp.xml"
        target = self.dir / "abc_room.ytyp"
        rage.to_bin(source, target)
        before = target.read_bytes()
        for path in (source, target):
            row = run("map", "routes", path, "--room", "abc_main", code=0)["interiors"][0]
            self.assertEqual(row["rooms"][0]["portals"], [0])
        self.assertEqual(before, target.read_bytes())
