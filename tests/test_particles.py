"""particle: finding effects, the code that shows them, effect files read and copied."""
import unittest
import xml.etree.ElementTree as ET

from support import Temp, needs, run

from fivemforge import data, particles, rage


def effect(name: str, rule: str, endless: bool, seconds: float) -> str:
    return f"""<Item><Name>{name}</Name><RefCount value="1"/><NumLoops value="{'0xFFFFFFFF' if endless else '0x0'}"/><DurationMin value="{seconds}"/><DurationMax value="{seconds}"/>
        <DistanceCullingCullDist value="60"/><EventEmitters><Item><EmitterRule>{rule}</EmitterRule><ParticleRule>{rule}</ParticleRule><ZoomScalarMin value="1"/><ZoomScalarMax value="1.5"/></Item>
        </EventEmitters><KeyframeProps>{'<Item/>' * 5}</KeyframeProps></Item>"""


def emitter(name: str) -> str:
    return f"<Item><Name>{name}</Name><RefCount value='2'/><KeyframeProps>{'<Item/>' * 10}</KeyframeProps></Item>"


def particle(name: str, picture: str, starts: str = "") -> str:
    return f"""<Item><Name>{name}</Name><RefCount value="2"/><EffectSpawnerOnCollision><EffectRule>{starts}</EffectRule></EffectSpawnerOnCollision>
        <ShaderVars><Item><Type value="Texture"/><TextureName>{picture}</TextureName></Item></ShaderVars></Item>"""


# Rain that splashes where it lands, and an effect with a picture nobody has.
OWN = f"""<ParticleEffectsList><Name>own_fx</Name>
    <EffectRuleDictionary>{effect("own_rain", "drops", True, 2)}{effect("own_splash", "splash", False, 0.5)}{effect("own_alone", "alone", False, 1)}</EffectRuleDictionary>
    <EmitterRuleDictionary>{emitter("drops")}{emitter("splash")}{emitter("alone")}</EmitterRuleDictionary>
    <ParticleRuleDictionary>{particle("drops", "ptfx_glow", "own_splash")}{particle("splash", "ptfx_sparks")}{particle("alone", "nobody_has_it")}</ParticleRuleDictionary></ParticleEffectsList>"""


class Finding(unittest.TestCase):
    def test_words_people_use(self):
        for words, part in {"firework": "firework", "money": "money_rain", "blood": "blood", "smoke grenade": "grenade", "sparks": "spark", "fire": "fire", "welding": "torch", "cigarette": "cig", "campfire": "campfire"}.items():
            got = run("particle", "play", *words.split(), code=0)
            self.assertIn(part, f"{got['dict']} {got['effect']}", words)
            self.assertIn(got["effect"], got["code"]["client"])
        self.assertIn("next", run("particle", "play", "zzzqq", code=2))
        self.assertIn("ent_amb_torch_fire", run("particle", "play", "core", "ent_amb_torch_fire", code=0)["effect"])
        self.assertIn("core has no effect", run("particle", "play", "core", "zzz", code=2)["error"])
        run("particle", "play", code=2)

    def test_the_table_knows_every_effect_of_the_lookup_list(self):
        table, listed = particles.effects(), data.table("particles", download=False)
        if not listed:
            self.skipTest("fivemforge setup gamedata")
        for d, e in ((row[0], row[1]) for row in listed.rows):
            self.assertIn(e.lower(), {n.lower() for n in table.get(d.lower(), {})}, d)

    def test_the_call_follows_the_effect(self):
        self.assertIn("StartParticleFxNonLoopedAtCoord", run("particle", "play", "scr_indep_fireworks", "scr_indep_firework_starburst")["code"]["client"])
        self.assertIn("StopParticleFxLooped", run("particle", "play", "scr_paletoscore", "cs_paleto_blowtorch")["code"]["client"])


@needs("sim")
class Code(Temp):
    RECORD = """
        local calls, asset, n = {}, nil, 0
        local function record(sim)
            sim:mock('HasNamedPtfxAssetLoaded', true)
            sim:mock('UseParticleFxAsset', function(name) asset = name end)
            for _, native in ipairs({ 'StartParticleFxNonLoopedAtCoord', 'StartParticleFxLoopedAtCoord' }) do
                sim:mock(native, function(effect, x)
                    assert(asset, 'no asset was chosen for this start')
                    asset, n = nil, n + 1
                    calls[n] = { effect = effect, x = x }
                    return n
                end)
            end
            sim:mock('StopParticleFxLooped', function(handle) calls[handle].stopped = true end)
        end
        local function burning()
            local count = 0
            for _, call in pairs(calls) do if not call.stopped then count = count + 1 end end
            return count
        end
    """
    ONCE = RECORD + """
        it('reaches only who is near', function()
            local sim = Sim.new({ setup = record })
            local near, far = sim:join('Near'), sim:join('Far')
            near:setCoords(100.0, 100.0, 30.0)
            far:setCoords(3000.0, 100.0, 30.0)
            sim:advance(200)
            sim:eval('fx', "exports.fx:showOnce(vec3(101.0, 100.0, 30.0))")
            sim:advance(500)
            expect(n):is(1)
            expect(calls[1].effect):is('scr_indep_firework_starburst')
        end)
    """
    LOOP = RECORD + """
        it('burns for everyone near, once, and goes out', function()
            local sim = Sim.new({ setup = record })
            local ann = sim:join('Ann')
            ann:setCoords(100.0, 100.0, 30.0)
            sim:eval('fx', "exports.fx:show('a', vec3(101.0, 100.0, 30.0))")
            sim:advance(5000)
            expect(n):is(1)

            local bob = sim:join('Bob') -- comes later
            bob:setCoords(100.0, 101.0, 30.0)
            sim:advance(3000)
            expect(burning()):is(2)

            bob:setCoords(3000.0, 100.0, 30.0)
            sim:advance(3000)
            expect(burning()):is(1)

            sim:eval('fx', "exports.fx:show('a', vec3(111.0, 100.0, 30.0))")
            sim:advance(3000)
            expect(burning()):is(1)
            expect(calls[n].x):is(111.0)

            sim:eval('fx', "exports.fx:show('a', nil)")
            sim:advance(3000)
            expect(burning()):is(0)

            sim:eval('fx', "exports.fx:show('b', vec3(101.0, 100.0, 30.0))")
            sim:advance(3000)
            expect(burning()):is(1)
            sim:stop('fx')
            expect(burning()):is(0)
        end)
    """

    def test_the_code_works(self):
        for words, spec in ((["scr_indep_fireworks", "scr_indep_firework_starburst"], self.ONCE), (["core", "ent_amb_torch_fire"], self.LOOP)):
            code = run("particle", "play", *words, code=0)["code"]
            res = self.resource("fx", {"client.lua": code["client"], "server.lua": code["server"], "tests/fx_spec.lua": spec})
            self.assertEqual(run("check", res)["findings"], [], words)
            result = run("test", res)
            self.assertEqual((result["passed"], result["failed"]), (1, 0), (words, result))


@needs("rage")
class Files(Temp):
    def setUp(self):
        super().setUp()
        xml = self.write("own_fx.ypt.xml", OWN)
        self.own = self.dir / "own_fx.ypt"
        rage.to_bin(xml, self.own)

    def test_what_a_file_holds(self):
        got = run("particle", "info", self.own, code=0)
        self.assertEqual({e["effect"]: e["ends"] for e in got["effects"]},
                         {"own_rain": "never, until it is stopped", "own_splash": "by itself, about 0.5 s", "own_alone": "by itself, about 1 s"})
        run("particle", "info", self.dir / "none.ypt", code=2)
        run("particle", "info", self.write("a.txt", "x"), code=2)
        self.assertEqual(run("particle", "info", self.write("broken.ypt", "x"), code=2)["exit"], 2)

    def test_a_copy_takes_what_it_starts_and_nothing_else(self):
        out = self.dir / "my_fx"
        got = run("particle", "copy", self.own, "--effect", "own_rain", "--name", "me_rain", "--out", out, "--scale", "2", "--once", "--seconds", "4", code=0)
        self.assertEqual((got["dict"], got["effect"], got["ends"], got["started_by_it"]), ("me_rain", "me_rain", "by itself, about 4 s", ["own_splash"]))
        self.assertEqual(got["pictures_from_the_game"], ["ptfx_glow", "ptfx_sparks"])
        self.assertEqual(run("check", out)["findings"], [])
        run("asset", "convert", out, "--to", "enhanced", code=0)
        self.assertEqual(run("check", out, "--edition", "both")["findings"], [])
        rage.to_xml(out / "stream" / "me_rain.ypt", self.dir / "back.xml", tex=self.dir / "tex")
        root = ET.parse(self.dir / "back.xml").getroot()
        self.assertEqual({r.findtext("Name") for r in root.find("ParticleRuleDictionary")}, {"drops", "splash"})
        rain = next(r for r in root.find("EffectRuleDictionary") if r.findtext("Name") == "me_rain")
        self.assertEqual([rain.find(f"EventEmitters/Item/ZoomScalar{m}").get("value") for m in ("Min", "Max")], ["2", "3"])

    def test_bad_input_is_explained(self):
        out = self.dir / "my_fx"
        copy = ["particle", "copy", self.own, "--out", out]
        self.assertIn("nobody_has_it", run(*copy, "--effect", "own_alone", "--name", "me_alone", code=2)["error"])
        self.assertIn("own_rain", run(*copy, "--effect", "nope", "--name", "me_rain", code=2)["fix"])
        self.assertIn("--name", run(*copy, "--effect", "own_rain", code=2)["error"])
        for name in ("core", "Me Rain", "a"):
            run(*copy, "--effect", "own_rain", "--name", name, code=2)
        run(*copy, "--effect", "own_rain", "--name", "me_rain", "--once", "--endless", code=2)
        run(*copy, "--effect", "own_rain", "--name", "me_rain", "--scale", "0", code=2)
        self.assertFalse(out.exists())
        run(*copy, "--effect", "own_rain", "--name", "me_rain", code=0)
        self.assertIn("--force", run(*copy, "--effect", "own_rain", "--name", "me_rain", code=2)["fix"])


if __name__ == "__main__":
    unittest.main()
