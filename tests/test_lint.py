"""The rules for manifests, scripts, networking and Enhanced: each one hits what it should, stays quiet where it should, and is right about real code."""
import argparse
import ast
import json
import random
import re
import string
import time
import unittest
from pathlib import Path

from support import FIXTURES, FRAMEWORKS, ROOT, Temp, needs, run

from fivemforge import leaks, lint
from fivemforge.resources import Resource
from fivemforge.util import read_text

MODULES = ("manifest", "scripts", "logic", "network", "nui", "motion", "enhanced", "economy")
RULES = {m for name in MODULES for m in re.findall(r'^rule\("([A-Z0-9-]+)"', read_text(ROOT / "src/fivemforge/lint" / f"{name}.py"), re.M)}
START = re.compile(r"^--@ ([A-Z][A-Z0-9-]+) (bad|good) (\S+)( enhanced)?$")
MORE = re.compile(r"^--@ \+ (\S+)$")


def cases():
    """(rule, 'bad' or 'good', edition, {file: text}, where it is written) for every case of the fixture files."""
    for path in sorted([*(FIXTURES / "lint").glob("*.lua"), *(FIXTURES / "noise").glob("*.lua")]):
        case = None
        for no, line in enumerate(read_text(path).splitlines(), 1):
            start, more = START.match(line), MORE.match(line)
            if start:
                if case:
                    yield case
                case = (start[1], start[2], "enhanced" if start[4] else "legacy", {start[3]: []}, f"{path.name}:{no}")
                lines = case[3][start[3]]
            elif more:
                lines = case[3].setdefault(more[1], [])
            elif case:
                lines.append(line)
        yield case


class Rules(Temp):
    def build(self, i, files) -> tuple:
        """The resource of a case, and the places its marks point to."""
        marks = {(rel, no) for rel, lines in files.items() for no, line in enumerate(lines, 1) if re.search(r"(--|//)!$", line)}
        text = {rel: "\n".join(re.sub(r"\s*(--|//)!$", "", x) for x in lines) + "\n" for rel, lines in files.items()}
        extra = text.pop("manifest", "")
        res = self.resource(f"{i}/case", text, extra + "\n".join(f"server_script '{f}'" for f in text if f == "server.js"))
        if "fxmanifest.lua" in text:
            (res / "fxmanifest.lua").write_text(text["fxmanifest.lua"], encoding="utf-8", newline="\n")
        return res, marks

    def test_every_case(self):
        for i, (rule, kind, edition, files, where) in enumerate(cases()):
            with self.subTest(f"{rule} {kind} {where}"):
                res, marks = self.build(i, files)
                out = run("check", res, "--edition", edition, "--full")
                self.assertIn("findings", out, out)
                found = out["findings"]
                hits = {(f["at"].split("case/")[-1].rsplit(":", 1)[0], int(f["at"].rsplit(":", 1)[1])) for f in found if f["rule"] == rule}
                if kind == "bad":
                    self.assertTrue(marks, "a bad case marks its lines")
                    self.assertEqual(marks, hits, found)
                    self.assertEqual([], [f for f in found if not f.get("fix")], "a finding says what to do")
                else:
                    self.assertEqual([], [f for f in found if f["rule"] == rule or f["level"] == "error" and f["rule"] in RULES])

    def test_every_rule_has_a_case_of_each_kind(self):
        only_bad = {"MANIFEST-CASE", "MANIFEST-STALE", "MANIFEST-NO-VERSION"}  # every other good case shows them quiet
        only_here = {"LOCALS-200", "SECRET-SENT", "SECRET-IN-SOURCE", "FONT-WOFF2"}  # the secrets: test_exposed, which makes its keys at run time; FONT-WOFF2: test_judge (binary files)
        have = {(c[0], c[1]) for c in cases()}
        self.assertEqual(set(), {(r, k) for r in RULES - only_here for k in ("bad", "good") if (r, k) not in have and not (k == "good" and r in only_bad)})

    def real_secrets(self, r) -> dict:
        """The fixtures hold only words that say they are invented; the shapes of real secrets are made here, at run time."""
        some = lambda n, extra="": "".join(r.choice(string.ascii_letters + string.digits + extra) for _ in range(n))  # noqa: E731
        digits = lambda n: str(r.randrange(10 ** (n - 1), 10 ** n))  # noqa: E731
        hook = lambda host, api="api": f"https://{host}/{api}/webhooks/{digits(19)}/{some(68, '_-')}"  # noqa: E731
        return {
            "webhook": hook("discord.com"), "webhook, old address": hook("discordapp.com"), "webhook, test client": hook("canary.discord.com"),
            "webhook, short id": f"https://discord.com/api/webhooks/{digits(17)}/{some(68, '_-')}", "webhook, api version": hook("discord.com", "api/v10"),
            "github": "gh" + "p_" + some(36), "github, fine grained": "github" + f"_pat_{some(22)}_{some(59)}", "stripe": "sk" + "_live_" + some(24),
            "database": f"mysql://{some(6)}:{some(14)}@{r.randrange(11, 99)}.0.0.5/game", "cfx": "cfx" + f"k_{some(20)}_{some(6)}",
            "bot": "M" + some(25) + "." + some(6) + "." + some(38, "_-"),
        }

    def test_secrets_of_real_shape(self):
        r = random.Random(2026)
        hexkey, longkey = f"{r.getrandbits(128):032x}", "".join(r.choice(string.ascii_letters + string.digits) for _ in range(40))
        lines = {what: ("client.lua", f"local target = '{value}'\nprint(target)\n", value) for what, value in self.real_secrets(r).items()}
        lines |= {
            "named, lua": ("client.lua", f"local apiKey = '{hexkey}'\nprint(apiKey)\n", hexkey), "named, table": ("shared.lua", f"Config = {{ steam_api_key = \"{longkey}\" }}\n", longkey),
            "named, lua index": ("shared.lua", f"Config = {{ ['secret_token'] = '{longkey}' }}\n", longkey),
            "named, js": ("ui.js", f"const settings = {{ accessToken: '{longkey}' }}\nconsole.log(settings)\n", longkey),
            "named, json": ("settings.json", f'{{ "apiKey": "{hexkey}" }}\n', hexkey),
        }
        for i, (what, (file, text, value)) in enumerate(lines.items()):
            sent = f"files {{ '{file}' }}\n" if not file.endswith(".lua") else ""
            with self.subTest(what):
                out = run("check", self.resource(f"{i}/case", {"client.lua": "print(1)\n", file: text}, sent))
                self.assertEqual([f"{file}:1"], [f["at"].split("case/")[-1] for f in out["findings"] if f["rule"] == "SECRET"], [f["rule"] for f in out["findings"]])
                self.assertNotIn(value, json.dumps(out), "a finding must not repeat the secret")
            with self.subTest(f"{what}, server only"):
                out = run("check", self.resource(f"{i}/quiet", {"client.lua": "print(1)\n", "server.lua": f"local target = '{value}'\nprint(#target)\n"}))
                self.assertEqual([], [f["at"] for f in out["findings"] if f["rule"] == "SECRET"])

    def test_secrets_never_ship_and_are_never_printed(self):
        for what, value in self.real_secrets(random.Random(7)).items():
            with self.subTest(what):
                text = f'set some_name "{value}" # end\n'
                self.assertEqual(1, len(list(leaks.find(text))), "found once, under one name")
                self.assertNotIn(value, leaks.mask(text))
                self.assertTrue(leaks.mask(text).endswith('" # end\n'), "only the secret goes")
                res = self.resource(f"{len(value)}/case", {"client.lua": "print(1)\n", "server.lua": f"local target = '{value}'\nprint(#target)\n"})
                refused = run("package", res, "--out", self.dir / "out", code=2)
                self.assertRegex(json.dumps(refused), r"server\.lua.*holds a |holds a .*server\.lua")
                self.assertNotIn(value, json.dumps(refused))
        hook = self.real_secrets(random.Random(8))["webhook, api version"]
        self.write("srv/server.cfg", f'set inventory:report "{hook}"\nensure case\n')
        self.resource("srv/resources/case", {"server.lua": "print(1)\n"})
        self.assertNotIn(hook, json.dumps(run("survey", self.dir / "srv", "--full")))
        for harmless in ("password = GetConvar('db_password', '')", "https://discord.com/api/webhooks/", "mysql://localhost/game", "mysql://user:password@localhost/game", "a.b.c", "ghost_rider"):
            self.assertEqual([], list(leaks.find(harmless)), harmless)

    def test_too_many_locals(self):
        many = "\n".join(f"local v{i} = {i}" for i in range(201)) + "\nprint(v1)\n"
        out = run("check", self.resource("case", {"server.lua": many}), code=1)
        self.assertRegex(" ".join(f["message"] for f in out["findings"]), "too many local variables|201")
        self.assertEqual(0, run("check", self.resource("fine", {"server.lua": "do\n" + many.replace("local v200 = 200\n", "") + "end\nlocal x = 1\nprint(x)\n"}))["errors"])

    def test_findings_name_place_and_way_out(self):
        res = self.resource("case", {"client.lua": "SetEntityHeading(PlayerPedId(), 90)\n"})
        f = next(f for f in run("check", res, code=1)["findings"] if f["rule"] == "NATIVE-FLOAT")
        self.assertIn("90.0", f["fix"])
        self.assertIn("heading", f["message"])

    def test_long_answers_are_cut_by_size_unless_asked(self):
        res = self.resource("case", {"client.lua": "".join(f"SetEntityHeading(PlayerPedId(), {n})\n" for n in range(1, 101))})
        out = run("check", res, code=1)
        self.assertLess(len(json.dumps(out)), 8000)
        self.assertEqual(100, len(out["findings"]) + out["not_shown"]["NATIVE-FLOAT"])
        self.assertEqual(100, len(run("check", res, "--limit", 500)["findings"]))
        self.assertEqual({"NATIVE-FLOAT": 98}, run("check", res, "--limit", 2)["not_shown"])
        self.assertEqual(100, len(run("check", res, "--full")["findings"]))

    def test_the_rule_list(self):
        listed = run("check", "--rules")["rules"]
        self.assertIn("SOURCE-LATE", listed["error"])
        self.assertEqual({"BOOL-COMPARE", "BOOL-OUT"}, set(run("check", "--explain", "bool")["rules"]))
        self.assertIn("scheduler", run("check", "--explain", "source-late")["why"])

    def test_the_next_step_fits_the_resource(self):
        script = {"server.lua": "print(1)\n"}
        for name, files, want in (("a", {**script, "tests/a_spec.lua": "it('x', function() end)\n"}, "check"), ("b", script, "check"),
                                  ("c", {"stream/c.ymap": "<CMapData/>"}, "asset check")):
            with self.subTest(name):
                following = run("check", self.resource(name, files, "this_is_a_map 'yes'"), code=0)["next"]
                self.assertTrue(following.startswith(f"fivemforge {want} "), following)
                self.assertEqual(want == "check", following.endswith("--run"), "scripts are used once, a map has nothing to use")

    def test_a_file_is_listed_and_parsed_once(self):
        """Each rule asks for the scripts of a resource; building that list again for each of them took most of a check."""
        report = lint.Report([Resource(FIXTURES / "bank")], [])
        self.assertIs(report.lua(report.resources[0]), report.lua(report.resources[0]))


KNOWN = {  # every error the rules report in the pinned sources, and why it is one
    ("spawnmanager.lua", "LOOP-NO-WAIT"): "waits for IsNewLoadSceneActive without Wait: the game thread cannot change it",
    ("client/modules/admin/commands.lua", "NATIVE-FLOAT"): "SetVehicleEngineHealth(vehicle, 1000) sets the health to 0",
    ("qb-core/client/functions.lua", "NATIVE-FLOAT"): "StartShapeTestCapsule with radius 1 has a radius of 0",
    ("qb-core/server/functions.lua", "CLIENT-MODEL"): "QBCore:Server:SpawnVehicle spawns any model for anyone",
    ("qb-inventory/server/functions.lua", "CLIENT-NAN"): "RemoveItem compares only: NaN passes, the stack becomes NaN and never runs out",
    ("qb-inventory/server/main.lua", "CLIENT-PLACE"): "openVending puts the shop where the client says it is",
    ("qb-weapons/server/main.lua", "REWARD-OPEN"): "TakeBackWeapon hands out a weapon to whoever calls it",
}


@needs("libs", "esx", "qbcore", "qbox")
class Corpus(unittest.TestCase):
    """Published sources that thousands of servers run: an error there is a real fault, or the rule is wrong."""

    def test_errors_in_the_frameworks_are_real(self):
        seen = set()
        for name in ("libs", "esx", "qbcore", "qbox"):
            for f in run("check", FRAMEWORKS / name, "--level", "error", "--full")["findings"]:
                place = next((k for k in KNOWN if k[0] in f["at"] and k[1] == f["rule"]), None)
                self.assertIsNotNone(place, f"{name}: {f['rule']} {f['at']} {f['message']}")
                seen.add(place)
        self.assertEqual(set(KNOWN), seen)

    def test_it_is_quick(self):
        """Processor time against Python's own parser on this machine, so that load moves both: about 15 times when this was written."""
        source = Path(argparse.__file__).read_text(encoding="utf-8")

        def cost(work) -> float:
            took = []
            for _ in range(2):     # the first run also fills caches
                began = time.process_time()
                work()
                took.append(time.process_time() - began)
            return min(took)

        parse = cost(lambda: [sum(1 for _ in ast.walk(ast.parse(source))) for _ in range(12)])
        self.assertLess(cost(lambda: run("check", FRAMEWORKS / "libs")), 25 * parse)


class Clean(unittest.TestCase):
    def test_the_sample_resources_are_clean(self):
        for name in ("shop", "bank"):
            for edition in ("legacy", "enhanced"):
                out = run("check", FIXTURES / name, "--edition", edition, code=0)
                self.assertEqual([], [f for f in out["findings"] if f["rule"] in RULES or edition == "legacy"], (name, edition))


if __name__ == "__main__":
    unittest.main()
