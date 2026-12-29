"""plan leads a wish for a feature to the module that makes it. None of these sentences stands in the route files."""
import re
import unittest

from support import run

from fivemforge import guides, modules, planning

# what is asked -> the routes that are right
ASKED = {
    "i want my players to be able to fish at the lake": "module-fishing",
    "ich will das spieler angeln können": "module-fishing",
    "quiero que los jugadores puedan pescar": "module-fishing",
    "make a script where u hunt animals and sell the skin": "module-hunting",
    "jagen von tieren mit häuten": "module-hunting",
    "players should mine ores in the quarry": "module-mining",
    "erz abbauen mit spitzhacke": "module-mining",
    "a lumberjack job where you chop down trees": "module-forestry",
    "bäume fällen und holz verkaufen": "module-forestry",
    "planting seeds that grow and harvesting them": "module-farming",
    "ein bauer job mit feldern": "module-farming",
    "let people pick mushrooms in the forest": "module-gathering",
    "i need an npc that talks to the player with answers to choose": "module-npc",
    "npc mit dialog und antworten": "module-npc",
    "a quest line with 5 steps and a reward at the end": "module-missions",
    "mission chain for a crew": "module-missions module-crew",
    "eine mission in mehreren schritten mit belohnung": "module-missions",
    "escort a vip mission": "module-missions",
    "players can make a group and invite friends": "module-crew",
    "skills that level up when you do stuff": "module-skills",
    "level system wie in rpg": "module-skills",
    "sistema de niveles y habilidades": "module-skills",
    "daily quests that reset every day": "module-dailies",
    "tägliche aufgaben für spieler": "module-dailies",
    "street racing with bets and a leaderboard": "module-race",
    "illegale straßenrennen": "module-race",
    "carreras ilegales con apuestas": "module-race",
    "players should buy houses and put stuff in a stash": "module-housing",
    "wohnungen kaufen": "module-housing",
    "comprar una casa": "module-housing",
    "a dog as a pet that walks behind me": "module-pets",
    "haustiere script": "module-pets",
    "flying a drone with a camera": "module-drone",
    "drohne mit kamera für die polizei": "module-drone",
    "a big storm that comes sometimes": "module-weather",
    "schnee event an weihnachten": "module-weather",
    "staff panel to ban and kick players": "module-admin-panel",
    "spieler melden system für das team": "module-admin-panel",
    "a black market guy who buys stolen stuff": "module-dealer",
    "schwarzmarkt": "module-dealer",
    "too much money on my server, i want taxes": "module-economy",
    "steuern auf einkommen": "module-economy",
    "memory minigame": "module-minigames",
    "safe cracking minigame": "module-minigames",
    "workbench where you craft lockpicks": "module-crafting",
    "werkbank zum herstellen": "module-crafting",
    "rob a store with friends and loot the registers": "module-robbery",
    "deliver parcels with a van to random houses": "module-delivery",
    "pakete ausliefern mit einem van": "module-delivery",
    "customers wave at my taxi and i drive them": "module-taxi",
    "taxifahrer der npcs fährt": "module-taxi",
    "an app inside lb phone where players post ads": "module-phone-app",
    "ich brauche eine app im handy": "module-phone-app",
    "survive against waves of zombies": "module-survival",
    "roulette where players bet their money": "wish-casino",
    "collecting evidence like bullet casings for detectives": "wish-police-tools",
    "blitzer an der straße der strafzettel schreibt": "module-speed-camera",
    "medics can revive knocked out players": "wish-medical",
    "gangs fight for zones on the map": "wish-territory",
    "a snake game with highscores on my phone": "module-arcade wish-phone-game",
    "freecam to make photos": "module-photo",
    "see how many cops are online": "module-scoreboard",
    "statistics of my server on a website": "wish-web-numbers",
    "one script that has fishing and skills together": "modules module-fishing module-skills",
    "how do i add a module to a script i already have": "modules",
}


class Routes(unittest.TestCase):
    def test_a_wish_leads_to_its_module(self):
        lost, first = [], 0
        for text, wanted in ASKED.items():
            ranked, _ = planning.rank(text)
            got = [it["id"] for _, it in ranked[:3]]
            first += bool(got) and got[0] in wanted.split()
            if not set(got) & set(wanted.split()):
                lost.append((text, got))
        self.assertLessEqual(len(lost), 2, lost)
        self.assertGreaterEqual(first / len(ASKED), 0.85, [(t, [i["id"] for _, i in planning.rank(t)[0][:2]]) for t, w in ASKED.items()
                                                            if [i["id"] for _, i in planning.rank(t)[0][:1]] != w.split()[:1]])

    def test_the_modules_the_routes_name_fit_together(self):
        for it in guides.intents():
            for step in it["steps"]:
                named = re.search(r"--with ([\w,-]+)", step.get("run", ""))
                if named:
                    with self.subTest(it["id"]):
                        modules.order(modules.split_names(named[1]))

    def test_every_module_has_a_route_or_is_a_building_block(self):
        text = " ".join(s.get("run", "") for it in guides.intents() for s in it["steps"]) + guides.guides()["modules"]["body"]
        for name, r in modules.known().items():
            if r["group"] != "library":
                with self.subTest(name):
                    self.assertRegex(text, rf"\b{name}\b")

    def test_the_answer_for_a_person_is_short_and_has_the_command(self):
        r = run("plan", "a fishing script for qbox", code=0)
        self.assertIn("--with fishing", str(r))
        self.assertIn("qbox", str(r))


if __name__ == "__main__":
    unittest.main()
