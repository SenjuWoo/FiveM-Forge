"""Uploads on a server that several people work on: nobody's work is written over, and none beside it goes unnoticed."""
import json
import re
import unittest
from unittest import mock

from support import ROOT
from test_host import SHOP, Hosted

from fivemforge.server import others, push, transfer

BANK = SHOP.replace("/shop/", "/bank/")
FAR_AWAY = SHOP.replace("/shop/", "/weather/")


class Collaboration(Hosted):
    def setUp(self):
        super().setUp()
        for folder, manifest in ((BANK, "dependency 'shop'\n"), (FAR_AWAY, "")):
            for root in (self.repo, self.far):
                p = root / folder
                p.mkdir(parents=True)
                (p / "fxmanifest.lua").write_bytes(f"fx_version 'cerulean'\ngame 'gta5'\n{manifest}server_script 'server.lua'\n".encode())
                (p / "server.lua").write_bytes(b"return 'first'\n")
                (root / SHOP / "config.lua").write_bytes(b"Config = { Price = 40 }\n")
        self.commit("three resources")
        self.git("tag", "-f", "live")
        self.edit(server_lua="return 2\n")

    def there(self, name: str, text: str) -> None:
        (self.far / name).write_bytes(text.encode())

    def test_an_upload_says_that_it_looked(self):
        r = self.push()
        self.assertTrue(r["ok"], r)
        self.assertIn("nobody else changed the 1 files of this upload or the 4 read beside them", r["others"])

    def test_a_change_beside_it_in_the_same_resource_stops_it(self):
        self.there(SHOP + "config.lua", "Config = { Price = 99 }\n")
        r = self.push()
        self.assertEqual((False, 0, [SHOP + "config.lua"]), (r["ok"], r["uploaded"], r["beside_yours"]))
        self.assertEqual("return 1\n", self.on_server("server.lua"))
        self.assertIn("--all --apply", r["next"])

    def test_a_change_in_a_resource_that_needs_this_one_stops_it(self):
        self.there(BANK + "server.lua", "return 'new bank'\n")
        self.assertEqual([BANK + "server.lua"], self.push()["beside_yours"])

    def test_a_change_far_away_does_not(self):
        self.there(FAR_AWAY + "server.lua", "return 'rain'\n")
        self.assertTrue(self.push()["ok"])

    def test_taken_in_and_committed_it_goes_up(self):
        self.there(SHOP + "config.lua", "Config = { Price = 99 }\n")
        self.push()
        self.assertTrue(self.sync(all_files=True, apply=True)["ok"])
        self.commit("from the server")
        r = self.push()
        self.assertTrue(r["ok"], r)
        self.assertEqual(("return 2\n", "Config = { Price = 99 }\n"), (self.on_server("server.lua"), self.on_server("config.lua")))

    def test_force_counts_only_for_what_was_shown(self):
        self.there(SHOP + "server.lua", "return 'his'\n")
        r = self.push(force=True)
        self.assertFalse(r["ok"])
        self.assertIn("did not count", r["force"])
        self.assertEqual("return 'his'\n", self.on_server("server.lua"))
        self.there(SHOP + "server.lua", "return 'his second'\n")
        self.assertFalse(self.push(force=True)["ok"], "he went on meanwhile: that was not shown")
        self.assertTrue(self.push(force=True)["ok"])
        self.assertEqual("return 'his second'", self.git("show", f"forge/server/host-example:{SHOP}server.lua"))

    def test_a_refusal_without_force_counts_as_shown(self):
        self.there(SHOP + "server.lua", "return 'his'\n")
        self.assertIn("Ask that person", self.push()["force"])
        self.assertTrue(self.push(force=True)["ok"])

    def test_somebody_writes_while_the_upload_is_prepared(self):
        real = transfer.rehearse

        def slow(job, there):
            self.there(SHOP + "server.lua", "return 'a second ago'\n")
            return real(job, there)

        with mock.patch.object(push.transfer, "rehearse", slow):
            r = self.push()
        self.assertEqual((False, [SHOP + "server.lua"]), (r["ok"], r["changed_just_now"]))
        self.assertEqual("return 'a second ago'\n", self.on_server("server.lua"))

    def test_the_way_back_is_never_held_up_by_neighbours(self):
        self.push()
        self.there(BANK + "server.lua", "return 'new bank'\n")
        self.assertTrue(self.back()["ok"])
        self.assertEqual("return 1\n", self.on_server("server.lua"))

    def test_a_way_back_over_newer_work_needs_a_look_first(self):
        self.push()
        self.there(SHOP + "server.lua", "return 'his'\n")
        self.assertFalse(self.back(force=True)["ok"])
        self.assertTrue(self.back(force=True)["ok"])

    def test_files_the_server_writes_itself_do_not_count(self):
        (self.repo / ".fivemforge.json").write_text('{"server_owned": ["*/shop/config.lua"]}', encoding="utf-8")
        self.there(SHOP + "config.lua", "Config = { Price = 99 }\n")
        self.assertTrue(self.push()["ok"])

    def test_a_dry_run_says_that_it_did_not_ask(self):
        self.assertIn("looks there first", self.push(dry_run=True)["checked"])

    def test_many_connected_files_are_counted_not_hidden(self):
        with mock.patch.object(others, "CONNECTED", 1):
            r = self.push()
        self.assertTrue(r["ok"])
        self.assertIn("1 files of connected resources", r["others_not_read"])


class Steps(unittest.TestCase):
    def test_no_list_of_steps_uploads_before_somebody_looked(self):
        wrong = []
        for p in sorted((ROOT / "src/fivemforge/knowledge/intents").glob("*.json")):
            for route in json.loads(p.read_text(encoding="utf-8")):
                runs = [s.get("run", "") for s in route["steps"]]
                upload = next((i for i, x in enumerate(runs) if re.search(r"(host|mailbox) push", x)), None)
                if upload is not None and not any("host sync" in x for x in runs[:upload]):
                    wrong.append(route["id"])
        self.assertEqual([], wrong)


del Hosted

if __name__ == "__main__":
    unittest.main()
