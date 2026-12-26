"""plan, guide and explain. `python tests/test_plan.py --report` shows every request that went wrong or has no route yet."""
import json
import re
import sys
import unittest

from support import FIXTURES, Temp, run

from fivemforge import guides, planning
from fivemforge.registry import COMMANDS, load
from fivemforge.util import dumps

EVAL = json.loads((FIXTURES / "plan_eval.json").read_text(encoding="utf-8"))["requests"]
SHORT = json.loads((FIXTURES / "plan_eval.json").read_text(encoding="utf-8"))["short"]


def fits(route: dict, wants: list[str]) -> bool:
    runs = [s["run"].removeprefix("fivemforge ") for s in route["steps"] if s.get("run")]
    return any(w == route["id"] or w.startswith("run:") and any((r + " ").startswith(w[4:] + " ") for r in runs) for w in wants)


def evaluate() -> dict:
    """{first, near, wrong, uncovered}: right at once, right among the answers, neither, and no such route yet."""
    routes, out = guides.intents(), {"first": [], "near": [], "wrong": [], "uncovered": []}
    for text, wants in EVAL:
        if not any(fits(r, wants) for r in routes):
            out["uncovered"].append((text, wants, ""))
            continue
        ranked, _ = planning.rank(text)
        shown = [it for s, it in ranked if s > 0.55 * ranked[0][0]][:5]
        shown += [it for _, it in planning.several(text, ranked[0][1])] if ranked else []
        got = ", ".join(f"{it['id']} {s:.2f}" for s, it in ranked[:3])
        key = "first" if shown and fits(shown[0], wants) else "near" if any(fits(it, wants) for it in shown) else "wrong"
        out[key].append((text, wants, got))
    return out


class Plan(unittest.TestCase):
    def test_requests_reach_their_route(self):
        r = evaluate()
        counted = len(r["first"]) + len(r["near"]) + len(r["wrong"])
        self.assertGreaterEqual(len(EVAL), 120)
        self.assertGreater(counted, 40)
        self.assertGreaterEqual(len(r["first"]) / counted, 0.90, r["near"] + r["wrong"])
        self.assertGreaterEqual((len(r["first"]) + len(r["near"])) / counted, 0.97, r["wrong"])

    def test_short_requests(self):
        """Three or four words, as people type them. They were used to choose the phrases, so they only show that nothing gets worse."""
        lost = []
        for text, wants in SHORT:
            ranked, _ = planning.rank(text)
            if not ranked or not fits(ranked[0][1], wants):
                lost.append((text, wants, [it["id"] for _, it in ranked[:3]]))
        self.assertGreaterEqual(1 - len(lost) / len(SHORT), 0.95, lost)

    def test_a_route_leads_to_every_command(self):
        """`ped find`, `catalog` and most of `live` were there, and nobody who began with `plan` ever read of them."""
        load()
        runs = [s["run"].split()[1:] for it in guides.intents() for s in it["steps"] if s.get("run")]
        lost = [name for name in COMMANDS if name not in {"plan", "capabilities"} and not any(r[0] == name for r in runs)]
        for name in COMMANDS:
            answer = run("capabilities", name, code=0)
            actions = next((o["choices"] for o in answer["options"] if o["name"] == "action" and o.get("choices")), [])
            lost += [f"{name} {a}" for a in actions if [name, a] not in [r[:2] for r in runs]]
        self.assertEqual([], lost)

    def test_a_framework_is_context(self):
        r = run("plan", "add a mechanic job to my qbox server", code=0)
        self.assertEqual((r["route"], r["understood"]), ("add-job", {"framework": "qbox"}))
        self.assertNotIn("<framework>", json.dumps(r))

    def test_typos_are_named(self):
        self.assertEqual(run("plan", "add a polcie job", code=0)["understood"]["read_as"], {"polcie": "police"})

    def test_several_jobs_in_one_request(self):
        r = run("plan", "sync the weather and add a police job", code=0)
        self.assertEqual({r["route"], *(m["route"] for m in r["also_needs"])}, {"world-sky", "add-job"})
        for m in r["also_needs"]:
            self.assertTrue(m["next"].startswith('fivemforge plan "'))

    def test_facts_come_with_the_answer(self):
        self.assertEqual(run("plan", "what does GetEntityCoords return")["lookup"], ["fivemforge native GetEntityCoords"])
        self.assertIn("fivemforge data blips police station", run("plan", "blip id for the police station")["lookup"])

    def test_a_pasted_error_is_explained(self):
        r = run("plan", "SCRIPT ERROR: @shop/server.lua:4: attempt to call a nil value (global 'PlayerPedId')", code=0)
        self.assertIn("only on the client", r["explains"][0]["here"])
        self.assertEqual(r["route"], "read-error")

    def test_nonsense(self):
        for text in ("zzxq vvkw", "knit a sweater for grandma"):
            self.assertIn("next", run("plan", text, code=1))

    def test_empty(self):
        for command in ("plan", "explain"):
            self.assertIn("next", run(command, " ", code=2))

    def test_answers_are_short(self):
        for text, _ in EVAL[::7]:
            with self.subTest(text):
                self.assertLess(len(dumps(run("plan", text, code=None)).encode()), 8000)


class Intents(unittest.TestCase):
    def test_every_route_is_complete_and_its_commands_exist(self):
        load()
        topics, ids = guides.guides(), [it["id"] for it in guides.intents()]
        self.assertEqual(len(ids), len(set(ids)), "an id is there twice")
        for it in guides.intents():
            with self.subTest(it["id"]):
                self.assertGreaterEqual(len(it["match"]), 4)
                self.assertTrue(it["title"] and it["steps"] and it.get("done"))
                for s in it["steps"]:
                    self.assertEqual(len({"run", "do"} & s.keys()), 1)
                for ref in it.get("guides", []):
                    topic, _, part = ref.partition("#")
                    self.assertIn(topic, topics)
                    if part:
                        self.assertIn(part, [guides.slug(n) for n, _ in guides.sections(topics[topic]["body"])])

    def test_commands_of_the_lookup_routes_exist(self):
        load()
        mine = {"find-native", "find-data", "find-hash", "read-error", "editor-setup", "update-data"}
        for it in guides.intents():
            for s in it["steps"] if it["id"] in mine else []:
                self.assertIn(s["run"].split()[1], COMMANDS)

    def test_a_route_finds_itself(self):
        """Its own phrases lead to it, else two routes claim the same words."""
        lost = []
        for it in guides.intents():
            for p in it["match"]:
                ranked, _ = planning.rank(p)
                if not ranked or it["id"] not in [r["id"] for _, r in ranked[:3]]:
                    lost.append(f"{it['id']}: {p}")
        self.assertEqual(lost, [])


class Guide(unittest.TestCase):
    def test_names_people_use(self):
        self.assertEqual(run("guide", "native", code=0)["topic"], "natives")
        self.assertEqual(run("guide", "vscode", code=0)["topic"], "editor")
        self.assertIn("text", run("guide", "natives#hashes", code=0))
        self.assertIn("natives", run("guide", "natvies", code=0)["topic"])

    def test_unknown_topic(self):
        self.assertIn("--kind guide", run("guide", "quantum", code=2)["next"])

    def test_every_guide_and_section_is_short(self):
        for topic, g in guides.guides().items():
            with self.subTest(topic):
                self.assertLess(len(dumps(run("guide", topic, code=0)).encode()), 10000)
                self.assertTrue(g["summary"] and g["keywords"])


class Explain(Temp):
    LOG = """[    c-scripting-core] Creating script environments for shop
[ script:shop] SCRIPT ERROR: @shop/client/main.lua:12: attempt to call a nil value (global 'GetGroundZFor3dCoord')
[ script:shop] SCRIPT ERROR: @shop/server/main.lua:4: attempt to call a nil value (global 'PlayerPedId')
[ script:shop] SCRIPT ERROR: @shop/server/main.lua:4: attempt to call a nil value (global 'PlayerPedId')
[ script:shop] SCRIPT ERROR: @shop/server/main.lua:9: attempt to call a nil value (global 'openShop')
Could not add data_file @shop/x.meta - invalid type DLCTEXT_FILE.
"""

    def test_a_log_file(self):
        rows = run("explain", self.write("f8.log", self.LOG), code=0)["items"]
        nil = [r for r in rows if "here" in r]
        self.assertEqual(
            [(r["at"], r["count"], r["line"]) for r in nil],
            [("shop/client/main.lua:12", 1, 2), ("shop/server/main.lua:4", 2, 3), ("shop/server/main.lua:9", 1, 5)],
        )
        self.assertIn("GetGroundZFor_3dCoord", nil[0]["here"])
        self.assertIn("only on the client", nil[1]["here"])
        self.assertIn("nothing in FiveM is called openShop", nil[2]["here"])
        self.assertTrue(any("data_file" in r["means"] for r in rows))

    def test_the_exact_entry_wins_over_the_general_one(self):
        for text, word in {
            "AnimStore Pool Full, Size == 20480": "emote packs",
            "TxdStore Pool Full, Size == 26000": "clothing packs",
            "Object Pool Full, Size == 2000": "script creates things",
            "failed to load ptFxName 'core2' - this may be caused by": "particle dictionary",
        }.items():
            rows = run("explain", text, code=0)["items"]
            self.assertEqual(len(rows), 1, text)
            self.assertIn(word, rows[0]["means"].lower())

    def test_unknown_text_and_files(self):
        r = run("explain", "some odd message about door locks", code=1)
        self.assertTrue(r["search"])
        self.assertIn("no such file", run("explain", "nowhere.log", code=2)["error"])
        self.assertEqual(run("explain", self.write("clean.log", "all good\n"), code=1)["next"], "fivemforge check <resource>")

    def test_patterns_are_real_and_rows_complete(self):
        for row in guides.errors():
            with self.subTest(row["match"]):
                self.assertTrue(row["means"] and row["fix"])
                self.assertFalse(row["rx"].search(""), "matches everything")
                for ref in re.findall(r"^[\w-]+(?=#|$)", row.get("guide") or ""):
                    self.assertIn(ref, guides.guides())


if __name__ == "__main__":
    if "--report" in sys.argv:
        result = evaluate()
        print({k: len(v) for k, v in result.items()})
        for kind in ("near", "wrong", "uncovered"):
            for text, wants, got in result[kind]:
                print(f"{kind:9} {text!r}  want {wants}  got {got}")
    else:
        unittest.main()
