"""plan: what people type must land on the right route. Add a line whenever a request went the wrong way."""
import sys
import unittest

from support import ROOT, run

sys.path.insert(0, str(ROOT / "src"))
from fivemforge import guides  # noqa: E402

ROUTES = {
    "ped-trouble": ["my ped has no head in the game", "my npc has no legs"],
    "vehicle-parts-missing": ["my car has parts missing", "my addon car is missing parts"],
    "vehicle-fix": ["parts of my car are invisible", "my boat is missing parts", "vehicle is missing body parts"],
    "mlo-fix": ["parts of my mlo are missing"],
    "clothing-trouble": ["clothing parts are missing on my ped"],
    "ped-create": ["make a headless horseman ped", "make a headless ped"],
    "own-framework": ["new roleplay server from nothing, own small framework (not qb or esx): characters, jobs, garages",
                      "i want a new server with my own framework, no esx", "make my own core", "new server with my own framework"],
    "script-for-own-core": ["make a shop for my own framework core", "a job for our own core"],
    "port-framework": ["port a script from esx to qbox", "translate an esx script", "convert this qbcore script to my custom framework"],
    "moving-things": ["car lift for my mechanic shop", "a gate that slides open for police cars"],
    "mlo-build": ["a speakeasy MLO with a bar in an alley, neon sign, entrance and office", "police MLO with working doors, npc guards and custom sounds"],
    "probe-assets": ["load all my addon cars ingame one by one and tell me whats broken", "check every one of my 40 addon cars in the game"],
    "ban-players": ["ban list for my server", "ban somebody by his discord"],
    "add-job": ["add a mechanic job to my qbox server", "new gang with ranks and a boss", "make a whitelisted police job"],
    "add-item": ["new item lockpick", "add an item with a picture to ox inventory"],
    "add-shop-vehicle": ["put my car in the dealership", "add a car to pdm"],
    "add-shop-stash": ["add a stash for the ballas gang", "add a 24/7 shop", "locker for police officers"],
    "survey": ["which framework is this server", "take over an existing server",
               "take over an undocumented qbcore server: map it, fix holes, update it, roll back"],
    "npc": ["spawn an npc that sells drugs", "hostile guards around the bank", "bodyguard that follows me"],
    "world-population": ["remove all npc cars", "disable cops", "less traffic"],
    "world-sky": ["sync weather and time for everyone", "power outage in the whole city"],
    "world-blips": ["show a blip on the map", "3d text over a door"],
    "make-server": ["set up a new qbox server for me", "i want a local dev server", "create an esx server", "set up a new server from nothing"],
    "run-server": ["my server does not start", "where does the license key go", "restart my server"],
    "cannot-join": ["my friends cannot join my server"],
    "publish-server": ["make the server public", "how do i secure my server"],
    "server-config": ["fix my server.cfg", "turn on onesync", "which game build for the newest dlc cars"],
    "permissions": ["make me admin on my server", "add a moderator group"],
    "server-database": ["oxmysql can't connect to the database", "import this sql file", "check my sql schema"],
    "live-test": ["restart my script and show me the errors", "take a screenshot in the game", "teleport me to these coords"],
    "server-performance": ["my server lags", "which resource uses the most ms", "thread hitch warning"],
    "server-update": ["update my artifacts", "a resource is blocked because of a security vulnerability"],
    "txadmin": ["save everything before the txadmin restart"],
    "camera": ["camera for my clothing preview", "cinematic intro when joining"],
    "new-script": ["make me a script", "i want a script where you press E and get a reward", "write a custom script for my rp server"],
    "job-script": ["make a mechanic job with duty and a boss menu", "taxi company script with ranks and boss actions", "job script with clock in"],
    "shop-script": ["black market shop script", "shop with limited stock that restocks"],
    "robbery-script": ["i need a store robbery", "bank heist with minimum cops", "house robery script"],
    "drug-script": ["let players sell weed to npcs on the street", "drug selling with police alerts", "corner selling"],
    "crafting-script": ["weed farm with processing"],
    "module-fishing": ["a fishing script with rods and bait and a market, 0.00ms"],
    "module-hunting": ["hunting script where players skin animals and sell the meat"],
    "module-mining": ["mining and smelting"],
    "module-crafting": ["crafting table for weapons"],
    "module-taxi": ["taxi job"],
    "garage-script": ["garage for player cars", "impound lot script"],
    "delivery-script": ["pizza delivery job", "garbage collector job with a truck", "trucker missions"],
    "mission-script": ["mission where you steal a truck guarded by npcs", "pve mission with a time limit"],
    "admin-commands": ["/goto and /bring commands", "command to delete all cars nearby for admins"],
    "connect-gate": ["whitelist for my server", "password on join", "only people with the discord role may join"],
    "discord": ["log to discord", "discord webhook for money transactions", "give admin by discord role"],
    "scheduler": ["start an event every day at 20:00", "cronjob every hour"],
    "vehicle-spawn": ["spawn a car with keys", "rental cars at the airport"],
    "item-effect": ["make the bandage usable", "item that gives armor when used"],
    "minigame": ["lockpicking minigame", "hacking game before the vault opens"],
    "dispatch": ["alert the cops when somebody robs", "911 call"],
    "instances": ["put every player in his own apartment instance", "routing buckets"],
    "safezone": ["green zone at the hospital", "no shooting area"],
    "player-data": ["how many hours did somebody play"],
    "migrations": ["add a column to my table with an update"],
    "txadmin-recipe": ["write a txadmin recipe"],
    "host-rollback": ["roll back the last upload", "my last upload broke the server, how do i get back"],
    "server-upload": ["server push", "upload my changes to the live server", "push my script to the server", "sftp upload", "script auf den gemieteten server laden"],
    "server-copy": ["copy my server to test locally", "dev copy of the server", "i want a staging server"],
    "clothing-number": ["clothing id 450", "which shirt is number 450 in the menu", "clothing number of a jacket"],
    "optimize-all": ["lod", "make lods for my props"],
    "server-backup": ["save my server every night", "bring back the database from yesterday"],
    "server-production": ["put my server on a linux vps for real players"],
    "typescript-script": ["fivem resource in typescript", "js instead of lua"],
    "csharp-script": ["c# script", "my .net.dll does not load"],
    "config-texts": ["translate my script to spanish", "put all settings in a config"],
    "finish-script": ["is this script ready to sell", "make my script professional"],
    "weapon-new": ["give me a sword addon for qbox", "i have a glb of a rifle and want it on my server"],
    "weapon-tune": ["make the ak do less dmg", "more recoil on every gun"],
    "weapon-fix": ["my gun pack crashes the server", "custom weapon is invisible"],
    "gun-sound": ["realistic gunshot sounds"],
    "sound-play": ["loud sound when the alarm goes off at the bank", "play a sound for players near the door"],
    "music-radio": ["add a boombox", "play song in the club for all"],
    "anim-play": ["the anim is stuck and my ped keeps sliding", "npc smoking a cigarette", "drunk walk"],
    "anim-together": ["handcuff animation with two players together", "synced scene with a bag"],
    "emote-menu": ["add emotes", "my own emots in rpemotes"],
    "anim-own": ["turn this mixamo fbx into a ycd", "make my own animation in blender"],
    "particles": ["smoke comes out of the engine", "fireworks at midnight"],
    "particle-own": ["edit a ypt"],
    "map-picture": ["postal", "custom map in the pause menu with postals"],
    "minimap-shape": ["radar round", "make the minimap bigger"],
    "scaleform": ["wasted screen like in gta", "instructional btns", "3 2 1 countdown before the race"],
    "mugshot": ["id card with a photo of the player"],
    "game-text": ["my label shows NULL", "custom font for drawtext"],
    "world-panel": ["i want a tv in my house showing youtube", "web page on a prop"],
    "ui-loading": ["custom loading screen with music"],
    "graphics-visuals": ["better graphics for everyone without a mod"],
    "read-error": ["my script gives attempt to index nil"],
    "audit-download": ["find out if a script has a backdoor"],
    "faster": ["script eats 2ms"],
    "stuck-joining": ["my friend times out after 10 minutes"],
}

# short and vague, as people really type; any of these routes helps
LOOSE = {
    "make cops respond to gunshots": ("dispatch",),
    "trade items between players": ("inventory-script", "new-script"),
    "upside down car": ("vehicle-fix", "admin-commands"),
    "wrong time of day": ("world-sky",),
    "cayo perico": ("interior-use", "find-data"),
    "add a new hospital": ("mlo-build", "map-place"),
    "night is too dark": ("graphics-visuals", "world-sky"),
    "cars disappear when i park them": ("garage-script", "owned-vehicles"),
    "prop floats above the ground": ("map-place", "mlo-change"),
    "two scripts use the same key": ("command-key",),
    "make the ui smaller": ("ui-restyle", "ui-look", "ui-fix"),
    "wardrobe in the house": ("appearance", "job-outfits"),
}


class Routes(unittest.TestCase):
    def test_requests_reach_their_route(self):
        have, wrong = {i["id"] for i in guides.intents()}, []
        for want, requests in ROUTES.items():
            self.assertIn(want, have)
            for q in requests:
                got = run("plan", q, code=None).get("route")
                if got != want:
                    wrong.append(f"{q!r}: {got}, expected {want}")
        self.assertEqual([], wrong)

    def test_short_requests_reach_a_route_that_helps(self):
        got = {q: run("plan", q, code=None).get("route") for q in LOOSE}
        self.assertEqual({}, {q: r for q, r in got.items() if r not in LOOSE[q]})

    def test_what_somebody_does_not_want(self):
        for text, framework in (("a shop script, not for qb or esx", None), ("a garage script without esx on qbox", "qbox"), ("esx shop with no database", "esx")):
            self.assertEqual(framework, run("plan", text, code=None).get("understood", {}).get("framework"), text)

    def test_a_list_of_jobs_comes_apart_in_the_order_of_work(self):
        got = run("plan", "take over an undocumented qbcore server: map it, fix holes, update it, roll back", code=0)
        self.assertEqual(["survey", "host-rollback", "server-update"], [x for x in got["order_of_work"] if x != "secure-script"])
        got = run("plan", "drift car and police car with sirens, a hoodie in 3 colours for male and female, and a melee weapon with icon and sound", code=0)
        self.assertLessEqual({"vehicle-handling", "vehicle-siren", "weapon-new"}, set(got["order_of_work"]))

    def test_nonsense_matches_nothing(self):
        self.assertFalse(run("plan", "zzxq vvkw", code=None)["ok"])

    def test_lesson3_and_held_out_paraphrases(self):
        cases = {
            "trace who fires the tow event": "change-impact",
            "what is the ESX call to pay a player": "framework-call",
            "take a snapshot before installing the patch": "server-backup",
            "clean up this crowded admin panel": "ui-restyle",
            "who emits the billing event": "change-impact",
            "trace where this command is registered": "change-impact",
            "find which script calls this export": "change-impact",
            "what is the qbox export to add cash": "framework-call",
            "esx function to check a player job": "framework-call",
            "qbcore call to remove an item": "framework-call",
            "tidy up this cluttered inventory screen": "ui-restyle",
            "declutter my messy hud": "ui-restyle",
            "polish the spacing in this tablet": "ui-restyle",
            "snapshot the server before an update": "server-backup",
            "save a server snapshot before patching": "server-backup",
            "take a snapshot of my shop ui": "ui-look",
            "capture a screenshot of my hud": "ui-look",
        }
        wrong = []
        for q, want in cases.items():
            got = run("plan", q, code=None)
            if got.get("route") != want:
                wrong.append(f"{q!r}: {got.get('route')}, expected {want} (also_fits={list((got.get('also_fits') or {}).keys())})")
        self.assertEqual([], wrong)

    def test_ambiguous_terse_requests_carry_note(self):
        for q in ("take a snapshot", "panel", "tow event"):
            with self.subTest(q=q):
                got = run("plan", q, code=None)
                if got.get("also_fits"):
                    self.assertTrue(got.get("note"), f"missing uncertainty note for {q!r}: {got}")

    def test_v0100_live_ops_and_density_routes(self):
        cases = {
            "hosted-mailbox": [
                "live push without restart",
                "hot reload my script on a rented server",
                "check online players on hosted server",
                "change convar live without restart",
            ],
            "map-conflict": [
                "count ymaps loaded at a place",
                "which maps fill MapDataLoadedNode",
                "map density around a location",
            ],
            "world-blips": ["blip for the hospital"],
            "voice-setup": ["voice is broken"],
        }
        wrong = []
        for want, qs in cases.items():
            for q in qs:
                got = run("plan", q, code=None)
                if got.get("route") != want:
                    wrong.append(f"{q!r}: {got.get('route')}, expected {want}")
        self.assertEqual([], wrong)


if __name__ == "__main__":
    unittest.main()
