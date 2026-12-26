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

    @needs("rage", "blender")
    def test_an_enhanced_model_stays_one(self):
        """It came back as a file for Legacy without a word, from asset lod, asset script and vehicle livery."""
        from fivemforge import rage
        from fivemforge.maps.drawable import Drawable, Shader

        d = Drawable("abc_box")
        for i in range(20):
            for k in range(20):
                d.mesh().polygon([(i, k, i % 3), (i + 1, k, i % 3), (i + 1, k + 1, i % 3)], [(0, 0), (1, 0), (1, 1)], Shader.of("cutout", {"DiffuseSampler": "a"}))
        old = self.dir / "old/abc_box.ydr"
        rage.to_bin(d.write(self.dir), old)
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
            self.assertEqual((400, ["default"]), (m["lods"]["high"]["triangles"], [x["shader"] for x in m["materials"]]), folder)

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
