"""Before work begins on a server that others work on: the forge says to look there first, until a look is recent and everything it found is taken in."""
from __future__ import annotations

import json
import os
import unittest
from contextlib import contextmanager

import test_host as host
from support import run

from fivemforge.server import connections, looked
from fivemforge.util import ForgeError


@contextmanager
def inside(folder):
    before = os.getcwd()
    os.chdir(folder)
    try:
        yield
    finally:
        os.chdir(before)


class Looked(host.Hosted):
    def setUp(self):
        super().setUp()
        connections.write(self.repo, {"active": "live", "connections": {"live": {"host": "host.example", "user": "me", "base": "resources"}}})

    def age(self, hours: float) -> None:
        file = self.repo / ".fivemforge" / "looked.json"
        kept = json.loads(file.read_text(encoding="utf-8"))
        for row in kept.values():
            row["when"] -= hours * 3600
        file.write_text(json.dumps(kept), encoding="utf-8")

    def look(self, **more) -> dict:
        return self.sync(all_files=True, **more)

    def test_never_looked_is_said_with_the_command(self):
        got = looked.due(self.repo)
        self.assertIn("never", got["why"])
        self.assertIn("fivemforge host sync --all", got["run"])

    def test_a_recent_look_is_enough_and_an_old_one_is_not(self):
        self.look()
        self.assertEqual(looked.due(self.repo), {})
        self.age(looked.STALE_HOURS + 1)
        self.assertIn("hours ago", looked.due(self.repo)["why"])

    def test_changes_that_are_not_taken_in_stay_said(self):
        self.put("server.lua", "return 7\n", self.far)
        self.look()
        got = looked.due(self.repo)
        self.assertIn("1 file", got["why"])
        self.assertIn("--apply", got["run"])
        self.look(apply=True)
        self.assertEqual(looked.due(self.repo), {})

    def test_what_saw_only_a_part_or_no_server_does_not_count(self):
        self.put("server.lua", "return 7\n", self.far)
        for more in ({}, {"all_files": True, "dry_run": True}, {"all_files": True, "since": "live"}, {"all_files": True, "test_dir": str(self.far)}):
            self.sync(**more)
            self.assertIn("never", looked.due(self.repo)["why"], more)

    def test_a_look_that_failed_does_not_count(self):
        with self.assertRaises(ForgeError):
            self.look(base="elsewhere")
        self.assertIn("never", looked.due(self.repo)["why"])

    def test_found_from_a_folder_inside_the_project(self):
        self.assertTrue(looked.due(self.repo / "resources" / "[local]" / "shop"))

    def test_a_shared_address_counts_as_a_server(self):
        (self.repo / ".fivemforge" / "connections.json").unlink()
        self.assertEqual(looked.due(self.repo), {})
        (self.repo / ".fivemforge.json").write_text('{"sftp": {"host": "play.example.net", "base": "/resources"}}', encoding="utf-8")
        self.assertIn("never", looked.due(self.repo)["why"])

    def test_no_server_says_nothing_and_makes_no_folder(self):
        bare = self.dir / "bare"
        bare.mkdir()
        self.assertEqual(looked.due(bare), {})
        with inside(bare):
            out = run("plan", "add a police job")
        self.assertNotIn("server_first", out)
        self.assertEqual(list(bare.iterdir()), [])

    def test_the_commands_that_begin_work_send_there_first(self):
        with inside(self.repo):
            for words in (("plan", "add a police job"), ("survey", "."), ("next",)):
                out = run(*words)
                self.assertIn("server_first", out, words)
                self.assertTrue(out["next"].startswith("fivemforge host sync --all"), (words, out["next"]))
            out = run("check", "resources/[local]/shop")
            self.assertIn("server_first", out)
            self.look()
            out = run("plan", "add a police job")
            self.assertNotIn("server_first", out)

    def test_named_from_outside_the_command_names_the_project(self):
        out = run("survey", str(self.repo))
        self.assertIn("--server", out["next"])

    def test_a_job_begins_with_the_look_once_and_asks_again_another_day(self):
        with inside(self.repo):
            out = run("plan", "upload my changes to the live server", "--start", ".")
            steps = json.loads((self.repo / ".fivemforge-jobs.json").read_text(encoding="utf-8"))["jobs"][0]["steps"]
            self.assertEqual(sum("host sync" in s.get("run", "") for s in steps), 1, steps)
            run("plan", "add a police job", "--start", ".")
            out = run("next")
            self.assertIn("host sync --all", out["next"])
            self.look()
            self.age(looked.STALE_HOURS + 1)
            out = run("next")
            self.assertIn("server_first", out)
            self.assertTrue(out["next"].startswith("fivemforge host sync --all"))


if __name__ == "__main__":
    unittest.main()
