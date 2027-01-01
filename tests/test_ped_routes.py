"""A source picture, a finished ped pack and a request for a name need different tools."""
from support import Temp, run

from fivemforge import guides
from fivemforge.clothing import appearance


class PedRoutes(Temp):
    def test_guide_look(self):
        example = guides.guides()["ped-create"]["body"].split("```json\n", 1)[1].split("```", 1)[0]
        look = appearance.payload(self.write("look.json", example))
        self.assertEqual(look["model"], "mp_m_freemode_01")

    def test_ped_sources(self):
        for request, action in (
            ("make a ped from an image", "from"),
            ("build a ped from an idea", "from"),
            ("turn a drawing into a ped", "from"),
            ("create a character from a prompt", "from"),
            ("convert body.glb to a ped", "from"),
            ("custom ped head from head.glb", "head"),
            ("ped head from a UV texture", "head"),
            ("compose a freemode ped", "compose"),
            ("bake a ped from look.json", "compose"),
            ("add a downloaded ped", "new"),
            ("who is this ped", "find"),
            ("my ped has no head in the game", "check"),
            ("parts of my custom ped are invisible", "check"),
            ("addon ped is missing its legs", "check"),
            ("find a ped by voice", "find"),
        ):
            with self.subTest(request):
                result = run("plan", request, code=0)
                if result["kind"] == "choose":
                    result = run(*result["next"].split()[1:], code=0)
                commands = [s["run"] for s in result["steps"] if s.get("run", "").startswith("fivemforge ped ")]
                self.assertTrue(commands, result["route"])
                self.assertEqual(commands[0].split()[2], action, result["route"])

    def test_creation_guide(self):
        result = run("plan", "make a ped from an image", code=0)
        section = "peds#from-an-idea-or-an-image"
        self.assertIn(section, result["guides"])
        text = run("guide", section, code=0)["text"]
        for command in ("ped from", "ped compose", "guide clothing"):
            self.assertIn(command, text)
