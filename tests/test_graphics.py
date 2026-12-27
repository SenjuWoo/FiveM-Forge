"""Tests for server-side graphics tooling, data tables, lint rules, and plan routing."""
import json
import sys
import unittest

from support import ROOT, Temp, needs, run

sys.path.insert(0, str(ROOT / "src"))
from fivemforge import data, graphics  # noqa: E402


class GraphicsData(unittest.TestCase):
    def test_tables_load_and_contain_real_keys(self):
        tc = data.table("timecycle-vars")
        tc_names = {r[0] for r in tc.rows}
        self.assertGreaterEqual(len(tc_names), 400)
        for key in (
            "postfx_tonemap_filmic_a",
            "postfx_exposure",
            "postfx_intensity_bloom",
            "chrom_aberration_coeff",
            "fog_density",
        ):
            self.assertIn(key, tc_names)

        vs = data.table("visualsettings")
        vs_names = {r[0] for r in vs.rows}
        self.assertGreaterEqual(len(vs_names), 1000)
        for key in (
            "misc.BloomIntensityClamp.HD",
            "car.defaultlight.day.emissive.on",
            "car.sirenlight.night.emissive.on",
            "reflection.tweaks.emissive.boost",
        ):
            self.assertIn(key, vs_names)

    def test_all_presets_use_only_verified_keys(self):
        tc_names = {r[0] for r in data.table("timecycle-vars").rows}
        vs_names = {r[0] for r in data.table("visualsettings").rows}
        for pid, preset in graphics.PRESETS.items():
            for var in preset["vars"]:
                self.assertIn(var, tc_names, f"{pid} uses unknown timecycle var {var}")
        for key in graphics.DEFAULT_VISUALSETTINGS:
            self.assertIn(key, vs_names, f"unknown visualsettings key {key}")

    def test_presets_stay_in_the_range_of_the_game(self):
        """The first number of a modifier replaces the value of the weather. As multipliers around 1 the presets
        took away the colours, the sun and the sky."""
        rng = graphics._tc_ranges()
        for pid, preset in graphics.PRESETS.items():
            for var, (v, _) in preset["vars"].items():
                _, _, low, high = rng[var]
                self.assertTrue(low <= v <= high, f"{pid}: {var}={v} is outside {low}..{high}")
                self.assertNotIn(var, (*graphics._OF_THE_HOUR, "postfx_intensity_bloom", "postfx_bright_pass_thresh"), pid)
            colour = preset["vars"].get("postfx_desaturation", (1.0,))[0]
            self.assertTrue(colour == 0 if pid == "noir" else 0.7 <= colour <= 1.4, f"{pid}: {colour}")

    def test_preset_curves_keep_the_middle_as_bright(self):
        def curve(x, a, b, c, d, e, f):
            return (x * (a * x + c * b) + d * e) / (x * (a * x + b) + d * f) - e / f

        def shown(x, p):
            return curve(x, *p[:6]) / curve(p[6], *p[:6])

        stock = (0.22, 0.3, 0.1, 0.2, 0.01, 0.3, 4.0)
        seen = 0
        for pid, preset in graphics.PRESETS.items():
            v = {k: x[0] for k, x in preset["vars"].items()}
            for tail in ("", "_bright"):
                if f"postfx_tonemap_filmic_a{tail}" not in v:
                    continue
                seen += 1
                p = [v[f"postfx_tonemap_filmic_{k}{tail}"] for k in "abcdefw"]
                self.assertAlmostEqual(shown(0.4, stock), shown(0.4, p), delta=0.01, msg=pid)
                steps = [shown(i / 20, p) for i in range(1, 200)]
                self.assertEqual(steps, sorted(steps), pid)
        self.assertGreaterEqual(seen, 6)

    def test_aces_filmic_curve_fit(self):
        import math

        def hable(x, a, b, c, d, e, f):
            return (x * (a * x + c * b) + d * e) / (x * (a * x + b) + d * f) - e / f

        def shown(x, p):
            return hable(x, *p[:6]) / hable(p[6], *p[:6])

        def aces_raw(x):
            return (x * (2.51 * x + 0.03)) / (x * (2.43 * x + 0.59) + 0.14)

        def srgb(u):
            u = max(0.0, min(1.0, u))
            return 12.92 * u if u <= 0.0031308 else 1.055 * (u ** (1.0 / 2.4)) - 0.055

        stock = (0.22, 0.3, 0.1, 0.2, 0.01, 0.3, 4.0)
        mid_target = shown(0.4, stock)
        v = {k: x[0] for k, x in graphics.PRESETS["aces-filmic"]["vars"].items()}
        p = [v[f"postfx_tonemap_filmic_{k}"] for k in "abcdefw"]
        w = p[6]
        # Match pre-exposure scaling so ACES(k*0.4)/ACES(k*w) == stock(0.4)
        lo, hi = 0.1, 2.0
        for _ in range(60):
            m = (lo + hi) * 0.5
            if aces_raw(m * 0.4) / aces_raw(m * w) < mid_target:
                lo = m
            else:
                hi = m
        k = (lo + hi) * 0.5
        xs = [2 ** (-6 + i * (math.log2(w) + 6) / 400) for i in range(401)]
        diffs = [abs(srgb(shown(x, p)) - srgb(aces_raw(k * x) / aces_raw(k * w))) * 255 for x in xs]
        self.assertLessEqual(max(diffs), 1.3)
        self.assertLessEqual(sum(diffs) / len(diffs), 0.4)
        self.assertAlmostEqual(shown(0.4, p), mid_target, delta=0.01)

    def test_presets_command(self):
        r = run("graphics", "presets")
        self.assertEqual(r["_exit"], 0)
        ids = [p["id"] for p in r["presets"]]
        self.assertEqual(len(ids), 7)
        self.assertIn("hdr-filmic", ids)
        self.assertIn("aces-filmic", ids)
        self.assertIn("clean-rp", ids)


class GraphicsResource(Temp):
    def test_new_resource_passes_checks(self):
        out = self.dir / "my_visuals"
        r = run("graphics", "new", "my_visuals", "--preset", "hdr-filmic", "--out", out)
        self.assertEqual(r["_exit"], 0, r)
        chk = run("graphics", "check", out)
        self.assertEqual(chk["_exit"], 0, chk)
        self.assertEqual(chk["errors"], 0)
        self.assertEqual(chk["warnings"], 0)
        lint_r = run("check", out, "--edition", "both", code=None)
        self.assertEqual([f for f in lint_r.get("findings", []) if f["level"] == "error"], [], lint_r)
        insp = run("graphics", "inspect", out / "timecycle" / "custom_grade.xml")
        self.assertEqual(insp["_exit"], 0, insp)
        self.assertIn("forge_hdr_filmic", insp["modifiers"]["items"])

    @needs("sim")
    def test_new_resource_spec_passes_in_sim(self):
        out = self.dir / "my_visuals"
        run("graphics", "new", "my_visuals", "--preset", "hdr-filmic", "--out", out)
        tr = run("test", out, code=None)
        self.assertEqual(tr["_exit"], 0, tr)
        self.assertEqual(tr.get("failed", 0), 0, tr)

    def test_graphics_check_catches_fake_and_broken_entries(self):
        bad = self.resource(
            "bad_visuals",
            {
                "stream/w_extrasunny.xml": "<timecycle_modifier_data><modifier name='bad' numMods='9'><toneMapping>1.0 0.0</toneMapping><postfx_intensity_bloom>8.0 0.0</postfx_intensity_bloom></modifier></timecycle_modifier_data>\n",
                "visualsettings.dat": "postfx.grain 0.5\nmisc.BloomIntensityClamp.HD 50.0\n",
                "client.lua": "print('hi')\n",
            },
            "fx_version 'cerulean'\ngame 'gta5'\nclient_script 'client.lua'\ndata_file 'VISUALSETTINGS_FILE' 'visualsettings.dat'\n",
        )
        r = run("graphics", "check", bad, code=None)
        self.assertEqual(r["_exit"], 1, r)
        msgs = " | ".join(f["message"] for f in r["findings"]["items"])
        self.assertIn("VISUALSETTINGS_FILE", msgs)
        self.assertIn("stream/", msgs)
        self.assertIn("toneMapping", msgs)
        self.assertIn("postfx.grain", msgs)
        self.assertIn("numMods=9", msgs)
        self.assertIn("postfx_intensity_bloom", msgs)
        self.assertIn("misc.BloomIntensityClamp.HD", msgs)


    def test_values_are_judged_by_the_game(self):
        f = self.dir / "a.xml"
        f.write_text(
            "<timecycle_modifier_data><modifier name='m' numMods='4'><postfx_desaturation>0.05 0</postfx_desaturation>"
            "<sky_hdr>1.1 0</sky_hdr><ssao_inten>40 0</ssao_inten><postfx_noise>0.1 0</postfx_noise></modifier>"
            "<modifier name='fine' numMods='1'><postfx_desaturation>1.2 0</postfx_desaturation></modifier></timecycle_modifier_data>",
            encoding="utf-8",
        )
        got = run("graphics", "check", f, code=None)["findings"]["items"]
        text = {x["level"]: x["message"] for x in got}
        self.assertEqual(3, len(got), got)
        self.assertIn("ssao_inten=40", text["warning"])
        self.assertNotIn("sky_hdr", text["warning"])
        self.assertTrue(any("black and white" in x["message"] for x in got))
        self.assertTrue(any("light of the hour: sky_hdr=1.1" in x["message"] for x in got))

    def test_force_keeps_foreign_files(self):
        out = self.dir / "mine"
        out.mkdir()
        (out / "notes.txt").write_text("keep", encoding="utf-8")
        self.assertEqual(run("graphics", "new", "mine", "--out", out, code=None)["_exit"], 2)
        self.assertEqual(run("graphics", "new", "mine", "--out", out, "--force")["_exit"], 0)
        self.assertEqual((out / "notes.txt").read_text(encoding="utf-8"), "keep")

    def test_check_reads_a_folder_of_resources_and_globs(self):
        self.resource(
            "looks",
            {"stream/any.xml": "<timecycle_modifier_data><modifier name='a' numMods='1'><fog_density>0.1 0.0</fog_density></modifier></timecycle_modifier_data>"},
            "fx_version 'cerulean'\ngame 'gta5'\nfiles { 'stream/*.xml' }\ndata_file 'TIMECYCLEMOD_FILE' 'stream/*.xml'\n",
        )
        r = run("graphics", "check", self.dir, code=None)
        self.assertEqual((r["_exit"], r["files_checked"], r["errors"], r["warnings"]), (0, 1, 0, 0), r)

    def test_nothing_claims_hdr_output(self):
        r = run("graphics", "presets")
        self.assertIn("no HDR output", r["hdr"]["enhanced"])


class GraphicsLint(Temp):
    def test_moon_rule(self):
        res = self.resource(
            "tc_moon",
            {"client.lua": "SetExtraTimecycleModifierStrength(0.5)\n"},
            "fx_version 'cerulean'\ngame 'gta5'\nclient_script 'client.lua'\n",
        )
        self.assertIn("TIMECYCLE-MOON", [f["rule"] for f in run("check", res, code=None)["findings"]])

    def test_default_modifier_counts_as_clear(self):
        res = self.resource(
            "tc_default",
            {"client.lua": "RegisterCommand('a', function() SetTimecycleModifier('cinema') end, false)\n"
             "RegisterCommand('b', function() SetTimecycleModifier('default') end, false)\n"},
            "fx_version 'cerulean'\ngame 'gta5'\nclient_script 'client.lua'\n",
        )
        self.assertNotIn("TIMECYCLE-LEAK", [f["rule"] for f in run("check", res, code=None)["findings"]])

    def test_visual_setting_loop_rule(self):
        bad = self.resource(
            "vs_bad",
            {"client.lua": "CreateThread(function() while true do SetVisualSettingFloat('misc.BloomIntensityClamp.HD', 4.0) Wait(0) end end)\n"},
            "fx_version 'cerulean'\ngame 'gta5'\nclient_script 'client.lua'\n",
        )
        r = run("check", bad, code=None)
        self.assertIn("VISUAL-SETTING-LOOP", [f["rule"] for f in r["findings"]])

        good = self.resource(
            "vs_good",
            {"client.lua": "CreateThread(function() for _, k in ipairs({'misc.BloomIntensityClamp.HD'}) do SetVisualSettingFloat(k, 4.0) end end)\n"},
            "fx_version 'cerulean'\ngame 'gta5'\nclient_script 'client.lua'\n",
        )
        r2 = run("check", good, code=None)
        self.assertNotIn("VISUAL-SETTING-LOOP", [f["rule"] for f in r2["findings"]])

    def test_timecycle_leak_rule(self):
        bad = self.resource(
            "tc_bad",
            {"client.lua": "CreateThread(function() SetTimecycleModifier('cinema') end)\n"},
            "fx_version 'cerulean'\ngame 'gta5'\nclient_script 'client.lua'\n",
        )
        r = run("check", bad, code=None)
        self.assertIn("TIMECYCLE-LEAK", [f["rule"] for f in r["findings"]])

        good = self.resource(
            "tc_good",
            {
                "client.lua": "CreateThread(function() SetTimecycleModifier('cinema') end)\n"
                "AddEventHandler('onResourceStop', function(n) if n == GetCurrentResourceName() then ClearTimecycleModifier() end end)\n"
            },
            "fx_version 'cerulean'\ngame 'gta5'\nclient_script 'client.lua'\n",
        )
        r2 = run("check", good, code=None)
        self.assertNotIn("TIMECYCLE-LEAK", [f["rule"] for f in r2["findings"]])


class GraphicsPlan(unittest.TestCase):
    def test_plan_routes_to_graphics(self):
        r = run("plan", "add nopixel style lightweight server side graphics and hdr color grading")
        self.assertEqual(r["_exit"], 0)
        blob = json.dumps(r).lower()
        self.assertIn("graphics", blob)


if __name__ == "__main__":
    unittest.main()
