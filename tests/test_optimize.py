"""Tests for performance lint rules, unified optimize scorecard, asset lod, and plan routing."""
import json
import re
import sys
import unittest
from pathlib import Path

from support import ROOT, Temp, needs, run

sys.path.insert(0, str(ROOT / "src"))


class PerfLint(Temp):
    def test_perf_loop_native_and_good_case(self):
        bad = self.resource(
            "perf_nat_bad",
            {
                "client.lua": "local spots = { vec3(0.0, 0.0, 0.0) }\n"
                "CreateThread(function()\n"
                "    while true do\n"
                "        for _, s in ipairs(spots) do\n"
                "            local d = GetDistanceBetweenCoords(GetEntityCoords(PlayerPedId()), s.x, s.y, s.z, true)\n"
                "        end\n"
                "        Wait(0)\n"
                "    end\n"
                "end)\n"
            },
            "fx_version 'cerulean'\ngame 'gta5'\nclient_script 'client.lua'\n",
        )
        r = run("check", bad, code=None)
        self.assertIn("PERF-LOOP-NATIVE", [f["rule"] for f in r["findings"]])

        good = self.resource(
            "perf_nat_good",
            {
                "client.lua": "local spots = { vec3(0.0, 0.0, 0.0) }\n"
                "CreateThread(function()\n"
                "    while true do\n"
                "        local pos = GetEntityCoords(PlayerPedId())\n"
                "        for _, s in ipairs(spots) do\n"
                "            local d = #(pos - s)\n"
                "        end\n"
                "        Wait(500)\n"
                "    end\n"
                "end)\n"
            },
            "fx_version 'cerulean'\ngame 'gta5'\nclient_script 'client.lua'\n",
        )
        r2 = run("check", good, code=None)
        self.assertNotIn("PERF-LOOP-NATIVE", [f["rule"] for f in r2["findings"]])

    def test_perf_loop_export(self):
        bad = self.resource(
            "perf_exp_bad",
            {
                "client.lua": "CreateThread(function()\n"
                "    while true do\n"
                "        local v = exports.my_core:getVal()\n"
                "        Wait(0)\n"
                "    end\n"
                "end)\n"
            },
            "fx_version 'cerulean'\ngame 'gta5'\nclient_script 'client.lua'\n",
        )
        r = run("check", bad, code=None)
        self.assertIn("PERF-LOOP-EXPORT", [f["rule"] for f in r["findings"]])

        good = self.resource(
            "perf_exp_good",
            {
                "client.lua": "local v = 0\n"
                "CreateThread(function()\n"
                "    while true do\n"
                "        v = exports.my_core:getVal()\n"
                "        Wait(1000)\n"
                "    end\n"
                "end)\n"
            },
            "fx_version 'cerulean'\ngame 'gta5'\nclient_script 'client.lua'\n",
        )
        r2 = run("check", good, code=None)
        self.assertNotIn("PERF-LOOP-EXPORT", [f["rule"] for f in r2["findings"]])

    def test_perf_broadcast_loop(self):
        bad = self.resource(
            "perf_bc_bad",
            {
                "server.lua": "local items = { 1, 2, 3 }\n"
                "for _, v in ipairs(items) do\n"
                "    TriggerClientEvent('shop:update', -1, v)\n"
                "end\n"
            },
            "fx_version 'cerulean'\ngame 'gta5'\nserver_script 'server.lua'\n",
        )
        r = run("check", bad, code=None)
        self.assertIn("PERF-BROADCAST-LOOP", [f["rule"] for f in r["findings"]])

        good = self.resource(
            "perf_bc_good",
            {
                "server.lua": "local items = { 1, 2, 3 }\n"
                "TriggerClientEvent('shop:update', -1, items)\n"
            },
            "fx_version 'cerulean'\ngame 'gta5'\nserver_script 'server.lua'\n",
        )
        r2 = run("check", good, code=None)
        self.assertNotIn("PERF-BROADCAST-LOOP", [f["rule"] for f in r2["findings"]])

    def test_paced_and_nested_loops_are_left_alone(self):
        res = self.resource(
            "perf_paced",
            {
                "server.lua": "CreateThread(function()\n    while true do\n        Wait(60000)\n"
                "        TriggerClientEvent('sync:time', -1, os.time())\n    end\nend)\n",
                "client.lua": "CreateThread(function()\n    while true do\n        exports.core:hint('wait')\n"
                "        while not IsControlPressed(0, 38) do Wait(0) end\n        Wait(1000)\n    end\nend)\n",
            },
            "fx_version 'cerulean'\ngame 'gta5'\nclient_script 'client.lua'\nserver_script 'server.lua'\n",
        )
        rules = {f["rule"] for f in run("check", res, code=None)["findings"]}
        self.assertFalse({r for r in rules if r.startswith("PERF-")}, rules)

    def test_broadcast_every_frame_is_a_warning(self):
        res = self.resource(
            "perf_bc_fast",
            {"server.lua": "CreateThread(function()\n    while true do\n        TriggerClientEvent('tick', -1)\n        Wait(0)\n    end\nend)\n"},
            "fx_version 'cerulean'\ngame 'gta5'\nserver_script 'server.lua'\n",
        )
        hits = [f["level"] for f in run("check", res, code=None)["findings"] if f["rule"] == "PERF-BROADCAST-LOOP"]
        self.assertEqual(hits, ["warning"])

    def test_perf_nui_backdrop(self):
        bad = self.resource(
            "perf_nui_bad",
            {
                "web/index.html": "<link rel='stylesheet' href='style.css'><div>hi</div>\n",
                "web/style.css": ".panel { backdrop-filter: blur(12px); }\n",
            },
            "fx_version 'cerulean'\ngame 'gta5'\nui_page 'web/index.html'\nfiles { 'web/index.html', 'web/style.css' }\n",
        )
        r = run("check", bad, code=None)
        self.assertIn("PERF-NUI-BACKDROP", [f["rule"] for f in r["findings"]])

        good = self.resource(
            "perf_nui_good",
            {
                "web/index.html": "<link rel='stylesheet' href='style.css'><div>hi</div>\n",
                "web/style.css": ".panel { background: rgba(12, 16, 24, 0.9); }\n",
            },
            "fx_version 'cerulean'\ngame 'gta5'\nui_page 'web/index.html'\nfiles { 'web/index.html', 'web/style.css' }\n",
        )
        r2 = run("check", good, code=None)
        self.assertNotIn("PERF-NUI-BACKDROP", [f["rule"] for f in r2["findings"]])


class OptimizeScorecard(Temp):
    def test_clean_resource_grades_a(self):
        clean = self.resource(
            "clean_res",
            {"client.lua": "RegisterCommand('hi', function() print('ok') end, false)\n"},
            "fx_version 'cerulean'\ngame 'gta5'\nclient_script 'client.lua'\n",
        )
        r = run("optimize", clean)
        self.assertEqual(r["_exit"], 0, r)
        self.assertEqual(r["grade"], "A")
        self.assertEqual(r["bars"]["code"]["status"], "pass")

    def test_dirty_resource_flags_issues(self):
        dirty = self.resource(
            "dirty_res",
            {
                "client.lua": "CreateThread(function() while true do SetVisualSettingFloat('misc.BloomIntensityClamp.HD', 3.0) Wait(0) end end)\n",
                "server.lua": "for i = 1, 5 do TriggerClientEvent('ev', -1, i) end\n",
                "web/index.html": "<link rel='stylesheet' href='s.css'>\n",
                "web/s.css": ".box { backdrop-filter: blur(8px); }\n",
            },
            "fx_version 'cerulean'\ngame 'gta5'\nclient_script 'client.lua'\nserver_script 'server.lua'\nui_page 'web/index.html'\nfiles { 'web/index.html', 'web/s.css' }\n",
        )
        r = run("optimize", dirty, code=None)
        self.assertEqual(r["_exit"], 1, r)
        self.assertIn(r["grade"], ("C", "D", "F"))
        rules = {i["rule"] for i in r["top_issues"]["items"]}
        self.assertIn("VISUAL-SETTING-LOOP", rules)
        self.assertIn("PERF-BROADCAST-LOOP", rules)
        self.assertIn("PERF-NUI-BACKDROP", rules)

    def test_folder_of_resources(self):
        for name in ("one", "two"):
            self.resource(name, {"client.lua": "print('hi')\n"}, "fx_version 'cerulean'\ngame 'gta5'\nclient_script 'client.lua'\n")
        r = run("optimize", self.dir)
        self.assertEqual((r["_exit"], r["resources"], r["grade"]), (0, 2, "A"), r)

    def test_plan_routes_to_optimize_and_lod(self):
        r = run("plan", "optimize my 3d model lods and lua code")
        self.assertEqual(r["_exit"], 0)
        blob = json.dumps(r).lower()
        self.assertIn("optimize", blob)
        self.assertIn("lod", blob)


class AssetLod(Temp):
    @needs("rage", "blender")
    def test_lod_builds_medium_and_low_preserving_metadata(self):
        # Build a clean multi-triangle UV sphere OBJ, convert via map prop, then run asset lod
        import math
        obj_path = self.dir / "sphere.obj"
        rings, segs = 12, 16
        verts, faces = [], []
        for i in range(rings + 1):
            phi = math.pi * i / rings
            for j in range(segs):
                theta = 2 * math.pi * j / segs
                verts.append((math.sin(phi) * math.cos(theta), math.sin(phi) * math.sin(theta), math.cos(phi) + 1.0))
        for i in range(rings):
            for j in range(segs):
                a = i * segs + j + 1
                b = i * segs + (j + 1) % segs + 1
                c = (i + 1) * segs + (j + 1) % segs + 1
                d = (i + 1) * segs + j + 1
                faces.append((a, b, c))
                faces.append((a, c, d))
        lines = [f"v {x:.4f} {y:.4f} {z:.4f}" for x, y, z in verts]
        lines += [f"f {a} {b} {c}" for a, b, c in faces]
        obj_path.write_text("\n".join(lines) + "\n", encoding="utf-8")

        prop_dir = self.dir / "lod_prop"
        mr = run("map", "prop", obj_path, "--out", prop_dir, "--name", "test_sphere", "--lods", "1", "--edition", "legacy", code=None)
        self.assertEqual(mr["_exit"], 0, mr)
        ydr = prop_dir / "stream" / "test_sphere.ydr"
        self.assertTrue(ydr.is_file())

        out_dir = self.dir / "lod_out"
        lr = run("asset", "lod", ydr, "--out", out_dir, "--med", "0.5", "--low", "0.25", code=None)
        self.assertEqual(lr["_exit"], 0, lr)
        row = lr["files"][0]
        self.assertIn("medium", row["triangles_after"])
        self.assertIn("low", row["triangles_after"])
        high_t = row["triangles_after"]["high"]
        self.assertLess(row["triangles_after"]["medium"], high_t)
        self.assertLess(row["triangles_after"]["low"], row["triangles_after"]["medium"])
        self.assertTrue(row["collision_kept"])
        run("asset", "xml", out_dir / "test_sphere.ydr", "--out", self.dir / "xml")
        text = next((self.dir / "xml").rglob("*.ydr.xml")).read_text(encoding="utf-8")
        far = [float(re.search(rf'<LodDist{n} value="([^"]+)"', text)[1]) for n in ("High", "Med", "Low")]
        self.assertTrue(0 < far[0] < far[1] < far[2], far)  # all 9998 would mean that the new levels are never drawn
        ac = run("asset", "check", out_dir / "test_sphere.ydr", code=None)
        self.assertEqual(ac["errors"], 0, ac)


if __name__ == "__main__":
    unittest.main()
