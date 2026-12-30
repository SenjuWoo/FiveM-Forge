"""Wishes about rules, money, sale and proof, as people type them, in three languages."""
import json
import unittest

from support import Temp, run

from fivemforge.util import KNOWLEDGE

WISHES = {
    "platform-rules": (
        "can i sell crates with random cars for euros",
        "is this server ok with the rules?",
        "can people buy lootboxes with ingame money on my server",
        "will rockstar shut me down if i use a ferrari",
        "erlaubt rockstar echte marken auf meinem server",
        "es legal vender coches por dinero real en mi servidor",
    ),
    "economy-balance": (
        "is my server economy good or bad",
        "new players take forever to afford a car",
        "die preise auf meinem server passen nicht zusammen",
        "how many hours of work for the first car on my server",
        "mein server hat zu viel geld im umlauf",
        "revisa los precios de mi servidor",
    ),
    "sell-resource": (
        "i made a garage script and want to put it on tebex",
        "give me everything i need to sell my car",
        "make my script look professional for buyers",
        "turn my hud into something i can sell",
        "ich möchte meine map auf tebex verkaufen",
        "preparar mi script para venderlo en tebex",
        "make a thumbnail and description for my script",
    ),
    "golden-samples": (
        "does this forge even work in the real game",
        "prove in the game that your cars and clothes work",
        "was hat die forge schon im spiel bewiesen",
        "which things of the forge are proven in the game",
    ),
    "gta6-port": (
        "bring vice city from gta 6 into my server",
        "can you import a gta 6 car",
    ),
    "ai-npc": (
        "i want a bartender npc you can really talk to with ai",
    ),
    "test-server-now": (
        "make me a test server",
        "schnell einen testserver bitte",
        "servidor de prueba en mi pc",
    ),
}


class Routes(Temp):
    def test_wishes_reach_their_route(self):
        for route, wishes in WISHES.items():
            for wish in wishes:
                with self.subTest(wish):
                    self.assertEqual(run("plan", wish, code=0)["route"], route)

    def test_ten_ways_of_asking(self):
        for row in json.loads((KNOWLEDGE / "intents" / "market.json").read_text(encoding="utf-8")):
            with self.subTest(row["id"]):
                self.assertGreaterEqual(len(row["match"]), 10)

    def test_what_is_impossible_is_said(self):
        d = run("plan", "port gta 6 car to fivem", code=0)
        self.assertIn("do not belong", d["steps"][0]["do"])


if __name__ == "__main__":
    unittest.main()
