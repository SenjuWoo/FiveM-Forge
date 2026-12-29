"""Tests for performance lint rules, unified optimize scorecard, asset lod, and plan routing."""
import json
import re
import sys
import unittest
import xml.etree.ElementTree as ET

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
    def test_a_clean_resource_costs_nothing(self):
        clean = self.resource(
            "clean_res",
            {"client.lua": "RegisterCommand('hi', function() print('ok') end, false)\n"},
            "fx_version 'cerulean'\ngame 'gta5'\nclient_script 'client.lua'\n",
        )
        r = run("optimize", clean)
        self.assertEqual(r["_exit"], 0, r)
        self.assertEqual(r["bars"]["scripts"]["status"], "good")
        self.assertEqual((r["most_expensive"], r["says"]), ([], "While nobody uses it, it does nothing on a player's PC; nothing expensive was found"))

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
        self.assertEqual("VISUAL-SETTING-LOOP", r["most_expensive"][0]["rule"])
        self.assertIn("runs in every frame", r["most_expensive"][0]["cost"])
        self.assertIn("also while nobody uses it", r["most_expensive"][0]["cost"])
        rules = {i["rule"] for i in r["most_expensive"] + r.get("others", {"items": []})["items"]}
        self.assertIn("VISUAL-SETTING-LOOP", rules)
        self.assertIn("PERF-BROADCAST-LOOP", rules)
        self.assertIn("PERF-NUI-BACKDROP", rules)

    def test_what_a_place_costs(self):
        shop = self.resource("stand", {"client.lua": """
local SPOT = vector3(120.0, -220.0, 54.0)
CreateThread(function()
    while true do
        local near = #(GetEntityCoords(PlayerPedId()) - SPOT) < 10.0
        if near then DrawMarker(1, SPOT.x, SPOT.y, SPOT.z, 0, 0, 0, 0, 0, 0, 1.0, 1.0, 1.0, 255, 0, 0, 100, false, false, 2, false, nil, nil, false) end
        Wait(near and 0 or 1000)
    end
end)
"""})
        r = run("optimize", shop, code=0)
        row = r["each_second"]["items"][0]
        self.assertAlmostEqual(row["calls_idle"], 2, delta=0.3, msg="two calls once a second far away")
        self.assertGreater(row["calls_at_a_place"], 150)
        self.assertIn("120.0, -220.0, 54.0", row["place"])
        self.assertEqual(r["most_expensive"], [], "a marker near by has to be drawn in every frame")

    def test_a_folder_of_many_is_run_on_request(self):
        for i in range(13):
            self.resource(f"r{i}", {"client.lua": "print('hi')\n"}, "fx_version 'cerulean'\ngame 'gta5'\nclient_script 'client.lua'\n")
        r = run("optimize", self.dir, code=0)
        self.assertIn("--deep runs them all", r["not_checked"][0])
        self.assertNotIn("each_second", r)

    def test_folder_of_resources(self):
        for name in ("one", "two"):
            self.resource(name, {"client.lua": "print('hi')\n"}, "fx_version 'cerulean'\ngame 'gta5'\nclient_script 'client.lua'\n")
        r = run("optimize", self.dir)
        self.assertEqual((r["_exit"], r["resources"], r["most_expensive"]), (0, 2, []), r)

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

    @needs("rage", "blender")
    def test_glow_and_the_model_itself_survive(self):
        """A sign: a finely cut board, and a strip whose vertex alpha is the glow, zero at both edges. Thinning took the middle of the
        strip first, and the export wrote the high model anew."""
        from fivemforge import rage
        from fivemforge.maps.drawable import Drawable, Shader

        d, up = Drawable("abc_sign"), (0.0, 0.0, 1.0)
        board, glow = Shader.of("default", {"DiffuseSampler": "abc_board"}), Shader.of("emissive_alpha", {"DiffuseSampler": "abc_glow"})

        def face(shader, spots, z, alphas):
            d.mesh().polygon([(x, y, z) for x, y in spots], [(x, y) for x, y in spots], shader, [(255, 255, 255, a) for a in alphas], up)
        for i in range(24):
            for k in range(24):
                x, y = i / 6, k / 6
                face(board, [(x, y), (x + 1 / 6, y), (x + 1 / 6, y + 1 / 6), (x, y + 1 / 6)], 0.02 * ((i * 7 + k * 3) % 5), [255] * 4)
            x = i / 6
            face(glow, [(x, 0), (x + 1 / 6, 0), (x + 1 / 6, 0.1), (x, 0.1)], 0.3, [0, 0, 191, 191])
            face(glow, [(x, 0.1), (x + 1 / 6, 0.1), (x + 1 / 6, 0.2), (x, 0.2)], 0.3, [191, 191, 0, 0])
        src = self.dir / "abc_sign.ydr"
        rage.to_bin(d.write(self.dir), src)
        row = run("asset", "lod", src, "--out", self.dir / "out", code=0)["files"][0]
        tris = row["triangles_after"]
        self.assertTrue(tris["high"] == row["triangles_before"]["high"] and tris["high"] > tris["medium"] >= tris["low"], tris)

        def read(p):
            rage.to_xml(p, self.dir / f"{p.parent.name}.xml")
            return ET.parse(self.dir / f"{p.parent.name}.xml").getroot()
        old, new = read(src), read(self.dir / "out/abc_sign.ydr")
        for part in ("ShaderGroup", "DrawableModelsHigh"):
            self.assertEqual(ET.tostring(old.find(part)), ET.tostring(new.find(part)), part)
        self.assertEqual(["3"] * 3 + ["0"], [new.find(f"Flags{n}").get("value") for n in ("High", "Med", "Low", "Vlow")])
        shaders = [s.findtext("Name") for s in new.findall("ShaderGroup/Shaders/Item")]
        for level in ("Medium", "Low"):
            strip = next(g for g in new.findall(f"DrawableModels{level}/Item/Geometries/Item")
                         if shaders[int(g.find("ShaderIndex").get("value"))] == "emissive")
            at = 3 + 3 * (strip.find("VertexBuffer/Layout/Normal") is not None) + 3
            alphas = [float(r.split()[at]) for r in strip.findtext("VertexBuffer/Data").strip().splitlines()]
            self.assertTrue(min(alphas) == 0 and max(alphas) > 150, (level, alphas[:9]))

    def plate(self, name: str, levels: dict, ends: dict, shaders=("default",)):
        """A bumpy plate of 20 x 20 fields as .ydr. levels: name -> how many fields one face of it spans; ends: LodDist by level."""
        from fivemforge import rage
        from fivemforge.maps.drawable import Drawable, Shader

        d = Drawable(name)
        for level, wide in levels.items():
            for i in range(0, 20, wide):
                for k in range(0, 20, wide):
                    at = [(x, y, 0.1 * ((x * 7 + y * 3) % 5)) for x, y in ((i, k), (i + wide, k), (i + wide, k + wide), (i, k + wide))]
                    look = Shader.of(shaders[k * len(shaders) // 20], {"DiffuseSampler": f"abc_{k * len(shaders) // 20}"})
                    d.mesh(level).polygon(at, [(x / 20, y / 20) for x, y, _ in at], look)
        text = d.to_xml()
        for end, far in ends.items():
            text = re.sub(rf'(<LodDist{end} value=")[^"]+', rf"\g<1>{far}", text)
        xml, out = self.dir / f"{name}.ydr.xml", self.dir / "in" / f"{name}.ydr"
        xml.write_text(text, encoding="utf-8")
        rage.to_bin(xml, out)
        return out

    @needs("rage", "blender")
    def test_levels_and_distances_of_the_author_stay(self):
        """A medium level of 58 triangles got a low one of 215 behind it, and the distance the author chose went from 50 to 15 m."""
        some = self.plate("abc_some", {"High": 1, "Medium": 2}, {"High": 37, "Med": 9998, "Low": 9998, "Vlow": 9998})
        few = self.plate("abc_few", {"High": 1, "Medium": 5}, {"High": 37, "Med": 9998, "Low": 9998, "Vlow": 9998})
        rows = {r["file"]: r for r in run("asset", "lod", self.dir / "in", "--out", self.dir / "out", code=0)["files"]}
        r = rows["abc_some.ydr"]
        self.assertEqual((["low"], 800, 200), (r["lods_added"], r["triangles_after"]["high"], r["triangles_after"]["medium"]))
        self.assertLess(r["triangles_after"]["low"], 170)
        self.assertEqual({"high": 37.0, "medium": 81.4, "low": 9998.0}, r["drawn_up_to_m"])
        r = rows["abc_few.ydr"]
        self.assertEqual(([], ["low"], {"high": 37.0, "medium": 9998.0}), (r["lods_added"], r["not_needed"], r["drawn_up_to_m"]))
        self.assertEqual(few.read_bytes(), (self.dir / "out/abc_few.ydr").read_bytes(), "nothing to add: the very same file")
        r = run("asset", "lod", some, "--out", self.dir / "all", "--force", code=0)["files"][0]
        self.assertEqual((["medium"], ["low"], 37.0), (r["lods_replaced"], r["lods_added"], r["drawn_up_to_m"]["high"]))

    @needs("rage", "blender")
    def test_the_most_triangles_and_levels_without_a_gap(self):
        src = self.plate("abc_cap", {"High": 1, "Medium": 2}, {"High": 37, "Med": 9998, "Low": 9998, "Vlow": 9998}, ("default", "cutout"))
        r = run("asset", "lod", src, "--out", self.dir / "cap", "--max-tris", "200", code=0)["files"][0]
        tris = list(r["triangles_after"].values())
        self.assertTrue(tris[0] <= 202 and tris == sorted(tris, reverse=True), r)
        self.assertEqual(["high", "medium"], r["lods_replaced"], "the old medium level would be as heavy as the new high one")
        self.assertNotIn("above_max_tris", r)
        one = self.plate("abc_one", {"High": 1}, {})
        r = run("asset", "lod", one, "--out", self.dir / "one", "--med", "0", "--low", "0.2", code=0)["files"][0]
        self.assertEqual((["high", "medium"], ["medium"]), (list(r["triangles_after"]), r["lods_added"]), "a file has no low level without a medium one")

    @needs("rage", "blender")
    def test_files_of_one_name_and_distances_that_do_not_rise(self):
        import shutil

        levels = {"High": 1, "Medium": 2}
        for folder, far in (("a", {"High": 0, "Med": 0}), ("b", {"High": 300, "Med": 200})):
            src = self.plate("abc_same", levels if folder == "a" else {"High": 1, "Medium": 4}, far)
            (self.dir / "all" / folder).mkdir(parents=True)
            shutil.move(src, self.dir / "all" / folder / src.name)
        r = run("asset", "lod", self.dir / "all", "--out", self.dir / "out", "--low", "0", code=0)
        self.assertEqual([("a/abc_same.ydr", 200, {"high": 0.0, "medium": 0.0}), ("b/abc_same.ydr", 50, {"high": 300.0, "medium": 200.0})],
                         [(x["file"], x["triangles_after"]["medium"], x["distances_were"]) for x in r["files"]])
        for x in r["files"]:
            self.assertTrue(0 < x["drawn_up_to_m"]["high"] < x["drawn_up_to_m"]["medium"] == 9998, x)
            self.assertTrue((self.dir / "out" / x["file"]).is_file())
        run("asset", "lod", self.dir / "all/a/abc_same.ydr", "--out", self.dir / "all/a", "--force", code=2)
        self.write("change.py", "pass\n")
        self.assertIn("twice", run("asset", "script", self.dir / "all", "--run", self.dir / "change.py", "--out", self.dir / "s", code=2)["error"])

    @needs("rage", "blender")
    def test_a_railing_does_not_become_a_sheet(self):
        """Two railings of the game got a low level with three times the surface of the one before, a metre outside a rail 20 cm thick. No model made here
        does that, so it needs the game's own, which `vanilla` keeps on a PC with the game."""
        import shutil

        from fivemforge import rage, vanilla

        real = next(iter(sorted(vanilla._cache().glob("places/*/39d4dfe5_sc1_03_railings_01.ydr"))), None)
        if real is None:
            self.skipTest("the railing of the game is not in the cache")
        src = self.dir / "abc_rail.ydr"
        shutil.copyfile(real, src)
        run("asset", "lod", src, "--out", self.dir / "out", code=0)
        rage.to_xml(self.dir / "out/abc_rail.ydr", self.dir / "back.xml")
        root = ET.parse(self.dir / "back.xml").getroot()

        def surface(level) -> float:
            total = 0.0
            for g in root.findall(f"DrawableModels{level}/Item/Geometries/Item"):
                spots = [[float(v) for v in r.split()[:3]] for r in g.findtext("VertexBuffer/Data").strip().splitlines()]
                index = [int(i) for i in g.findtext("IndexBuffer/Data").split()]
                for t in range(0, len(index), 3):
                    a, b, c = (spots[i] for i in index[t:t + 3])
                    u, v = [q - p for p, q in zip(a, b)], [q - p for p, q in zip(a, c)]
                    total += sum((u[i - 2] * v[i - 1] - u[i - 1] * v[i - 2]) ** 2 for i in range(3)) ** 0.5 / 2
            return total
        self.assertGreater(surface("Medium"), 2 * surface("High"), "the medium level of the game is wide itself, and it stays")
        if root.find("DrawableModelsLow/Item") is not None:
            self.assertLess(surface("Low"), 1.3 * surface("Medium"))

    @needs("rage", "blender")
    def test_no_vertex_is_thrown_out(self):
        """An apartment house of the game, made much lighter, got a spike 2.7 m below its floor."""
        import shutil

        from fivemforge import rage, vanilla

        real = next(iter(sorted(vanilla._cache().glob("places/*/74b5c887_db_apart_03_.ydr"))), None)
        if real is None:
            self.skipTest("the house of the game is not in the cache")
        src = self.dir / "abc_house.ydr"
        shutil.copyfile(real, src)
        run("asset", "lod", src, "--max-tris", "700", "--force", "--out", self.dir / "out", code=0)

        def box(file, level):
            rage.to_xml(file, self.dir / "box.xml")
            rows = [[float(v) for v in r.split()[:3]] for g in ET.parse(self.dir / "box.xml").getroot().findall(f"DrawableModels{level}/Item/Geometries/Item")
                    for r in g.findtext("VertexBuffer/Data").strip().splitlines()]
            return [min(c) for c in zip(*rows)], [max(c) for c in zip(*rows)]
        lo, hi = box(src, "High")
        for level in ("High", "Medium"):
            low, high = box(self.dir / "out/abc_house.ydr", level)
            self.assertLess(max([a - b for a, b in zip(lo, low)] + [b - a for a, b in zip(hi, high)]), 0.02, level)

    @needs("rage", "blender")
    def test_materials_are_found_again(self):
        """Five models of the game have a material without a preset, and those were written anew, without some of their textures. A model whose
        materials cannot be found is left out, and the others are still made."""
        from unittest import mock

        from fivemforge import rage
        from fivemforge.assets import lod

        src = self.plate("abc_blank", {"High": 1}, {}, ("default", "cutout"))
        xml = self.dir / "abc_blank.ydr.xml"
        xml.write_text(xml.read_text(encoding="utf-8").replace("<FileName>default.sps</FileName>", "<FileName></FileName>"), encoding="utf-8")
        rage.to_bin(xml, src)
        self.plate("abc_other", {"High": 1}, {})
        real = lod._graft
        with mock.patch.object(lod, "_graft", lambda old, *a: "abc_other" not in str(old) and real(old, *a)):
            r = run("asset", "lod", self.dir / "in", "--out", self.dir / "out", code=0)
        self.assertEqual((["abc_blank.ydr"], ["abc_other.ydr"]), ([x["file"] for x in r["files"]], [x["file"] for x in r["skipped"]]))
        self.assertFalse((self.dir / "out/abc_other.ydr").exists())
        rage.to_xml(self.dir / "out/abc_blank.ydr", self.dir / "back.xml")
        back = ET.parse(self.dir / "back.xml").getroot()
        used = [[int(g.find("ShaderIndex").get("value")) for g in back.findall(f"DrawableModels{n}/Item/Geometries/Item")] for n in ("High", "Medium")]
        self.assertEqual(used[0], used[1])

    def test_what_sollumz_and_the_converter_make_of_collision(self):
        from fivemforge import rage

        one = "1 0 0 0\n0 1 0 0\n0 0 1 0\n0 0 0 1"
        for matrix, left in ((one, 1), (one.replace("1 0 0 0", "1 0 0 5"), 2)):
            p = self.dir / "a.ydr.xml"
            p.write_text(f'<Drawable><Bounds type="Box"><CompositeTransform>{matrix}</CompositeTransform><Children><Item><CompositeTransform>{one}'
                         "</CompositeTransform></Item></Children></Bounds></Drawable>", encoding="utf-8")
            rage.plain_bounds(p)
            self.assertEqual(left, p.read_text(encoding="utf-8").count("<CompositeTransform>"))
        # two equal surfaces come back as one: 21 in a building of the game, 20 after it was written
        kinds = [3, 7, 3]
        p.write_text("<Drawable><Bounds><Children><Item><Materials>" + "".join(f'<Item><Type value="{k}" /></Item>' for k in kinds)
                     + "</Materials></Item></Children></Bounds></Drawable>", encoding="utf-8")
        lost = "Drawable/Bounds/Children/Item[0]/Materials/Item[2]/Type@value = 3"
        self.assertEqual([], rage._without_doubles(p, {"not_imported": [lost]})["not_imported"])
        both = [lost, lost.replace("Item[2]", "Item[1]")]
        self.assertEqual(both, rage._without_doubles(p, {"not_imported": both})["not_imported"], "one double, two gone: a loss")

    @needs("rage", "blender")
    def test_an_enhanced_model_stays_one(self):
        """It came back as a file for Legacy without a word, from asset lod, asset script and vehicle livery."""
        from fivemforge import rage

        old = self.plate("abc_box", {"High": 1}, {}, ("cutout",))
        run("asset", "convert", old, "--to", "enhanced", "--out", self.dir / "new", code=0)
        new = self.dir / "new/abc_box.ydr"  # a folder in --out keeps the name of the file
        self.assertEqual("enhanced", rage.header(new)["edition"])
        row = run("asset", "lod", new, "--out", self.dir / "lod", code=0)["files"][0]
        self.assertEqual(["medium", "low"], row["lods_added"])
        self.write("change.py", "pass\n")
        run("asset", "script", new, "--run", self.dir / "change.py", "--out", self.dir / "script", code=0)
        for folder in ("lod", "script"):
            made = self.dir / folder / "abc_box.ydr"
            self.assertEqual("enhanced", rage.header(made)["edition"], folder)
            m = rage.inspect([made])[0]["models"][0]
            self.assertEqual((800, ["default"]), (m["lods"]["high"]["triangles"], [x["shader"] for x in m["materials"]]), folder)

    @needs("rage")
    def test_a_shader_the_game_does_not_have(self):
        """cutout.sps is a preset of the shader `default`; versions before 0.5.1 wrote it as a shader of its own."""
        from fivemforge import rage
        from fivemforge.maps.drawable import Drawable, Shader

        d = Drawable("abc_leaf")
        d.mesh().polygon([(0, 0, 0), (1, 0, 0), (1, 1, 0)], [(0, 0), (1, 0), (1, 1)], Shader.of("cutout", {"DiffuseSampler": "a"}))
        good, bad = d.write(self.dir), self.dir / "abc_old.ydr.xml"
        bad.write_text(good.read_text(encoding="utf-8").replace("<Name>default</Name>", "<Name>cutout</Name>"), encoding="utf-8")
        for xml, hits in ((good, 0), (bad, 1)):
            made = self.dir / xml.name.removesuffix(".xml")
            rage.to_bin(xml, made)
            found = json.dumps(run("asset", "check", made, code=None))
            self.assertEqual(hits, found.count("names a shader the game does not have: cutout (a preset of default)"), found[:900])

    def test_the_mask_of_render_buckets(self):
        """Every one of 2,000 levels in the game's own files holds the bits of the buckets it uses, not the number of its models."""
        from fivemforge import rage
        from fivemforge.maps.drawable import Drawable, Shader

        d = Drawable("abc_pane")
        for name in ("default", "cutout"):
            d.mesh().polygon([(0, 0, 0), (1, 0, 0), (1, 1, 0)], [(0, 0)] * 3, Shader.of(name, {"DiffuseSampler": "a"}))
        d.mesh("Low").polygon([(0, 0, 0), (1, 0, 0), (1, 1, 0)], [(0, 0)] * 3, Shader.of("cutout", {"DiffuseSampler": "a"}))
        text = d.to_xml()

        def flags(t):
            return re.findall(r'<Flags(?:High|Med|Low|Vlow) value="(\d+)"', t)
        self.assertEqual(["9", "0", "8", "0"], flags(text))
        self.assertEqual([("default", "default.sps"), ("default", "cutout.sps")], re.findall(r"<Name>(\w+)</Name><FileName>([^<]+)", text))
        p = self.dir / "car.yft.xml"  # as Sollumz writes it, with a second part that borrows the shaders of the first
        plain = re.sub(r'(<Flags(?:High|Low) value=")\d+', r"\g<1>1", text)
        part = re.sub(r"<ShaderGroup>.*</ShaderGroup>\n", "", plain[plain.index("<Drawable>"):], flags=re.S)
        p.write_text("<Fragment>" + plain[plain.index("<Drawable>"):] + "<Children><Item>" + part + "</Item></Children></Fragment>", encoding="utf-8")
        self.assertTrue(rage.draw_masks(p))
        self.assertEqual(["9", "0", "8", "0"] * 2, flags(p.read_text(encoding="utf-8")))
        self.assertFalse(rage.draw_masks(p))


if __name__ == "__main__":
    unittest.main()
