"""knowledge/errors/scripts.json: each message is one that the library, compiler or framework really prints, and hits one row."""
import json
import re
import unittest

from support import ROOT, run

MESSAGES = [
    "attempted to load invalid model 'prop_nothing'",
    "attempted to load invalid animDict 'anim@nothing'",
    "No context menu of such id found.",
    "No menu title was provided.",
    "callback 'shop:buy' is already owned by resource 'shop'",
    "file 'config.client' not found\n\tno file '@shop/config/client.lua'",
    "circular-dependency occurred when loading module 'config'",
    "failed to resolve callback (waited 5000.0ms)",
    "received nil for stash slots (expected number)",
    "attempted to load active player's inventory a secondary time",
    "es_extended has not been configured to enable support for ox_inventory!",
    "ox_inventory/data/items.lua could not be read",
    "ESX Default Inventory is disabled in config, please enable it to use this resource.",
    'cannot pay ABC12345. job "tuner" does not have grade 3',
    "event ^5'esx:addWeapon'^1 Has Been Removed. Please use ^5xPlayer.addWeapon^1 Instead!",
    "Player ID:^51 Tried remove a Invalid count -> -3 of bread",
    "Could not cast event argument from Double to Int32",
    "Failed to run a tick for Main: System.NullReferenceException",
    "Error invoking event handlers for meet:accept: System.Exception",
    'error : Could not resolve SDK "CitizenFX.Sdk.Client". Exactly one of the probing messages below indicates why',
    "error NU1103: Unable to find a stable package CitizenFX.FiveM.Server with version (>= 0.0.0)",
    "error CS0246: The type or namespace name 'BaseScript' could not be found",
    "src/t.ts(1,1): error TS2304: Cannot find name 'onNet'.",
    "error TS5108: Option 'target=ES5' has been removed. Please remove it from your configuration.",
    'X [ERROR] Could not resolve "nofile"',
    'X [ERROR] Top-level await is currently not supported with the "cjs" output format',
    "no *_spec.lua under shop",
    "shop: 2 mistake(s) in the config",
]


class ScriptErrors(unittest.TestCase):
    def test_every_message_is_known_and_every_row_is_used(self):
        rows = json.loads((ROOT / "src/fivemforge/knowledge/errors/scripts.json").read_text(encoding="utf-8"))
        used = set()
        for text in MESSAGES:
            with self.subTest(text):
                hits = [i for i, r in enumerate(rows) if re.search(r["match"], text, re.I)]
                self.assertEqual(len(hits), 1)
                used.update(hits)
        self.assertEqual([r["match"] for i, r in enumerate(rows) if i not in used], [])

    def test_explain_answers(self):
        r = run("explain", MESSAGES[8], code=0)
        self.assertIn("slots", r["items"][0]["fix"])


if __name__ == "__main__":
    unittest.main()
