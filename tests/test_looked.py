"""Before work begins on a server that others work on: the forge says to look there first, and what the look found is not forgotten."""
from __future__ import annotations

import json
import os
import unittest
from contextlib import contextmanager
from pathlib import Path
from unittest import mock

import test_host as host
from support import run
from test_host import SHOP

from fivemforge.server import connections, looked, panel
from fivemforge.util import ForgeError
from fivemforge.work import job


@contextmanager
def inside(folder):
    before = os.getcwd()
    os.chdir(folder)
    try:
        yield
    finally:
        os.chdir(before)


class Project(host.Hosted):
    """A project with one saved server."""

    def setUp(self):
        super().setUp()
        connections.write(self.repo, {"active": "live", "connections": {"live": {"host": "host.example", "user": "me", "base": "resources"}}})

    def age(self, hours: float) -> None:
        """As if everything so far had happened `hours` earlier."""
        file = self.repo / ".fivemforge" / "looked.json"
        kept = json.loads(file.read_text(encoding="utf-8"))
        for row in kept.values():
            row["when"] -= hours * 3600
            for found in row["new"]:
                found["when"] -= hours * 3600
        file.write_text(json.dumps(kept), encoding="utf-8")

    def look(self, **more) -> dict:
        return self.sync(all_files=True, **more)

    def jobs(self) -> list[dict]:
        return json.loads((self.repo / ".fivemforge-jobs.json").read_text(encoding="utf-8"))["jobs"][0]["steps"]


class Looked(Project):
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
        self.assertIn("server.lua", got["why"])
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

    def test_only_the_named_project_is_asked_about(self):
        other = self.dir / "other"
        other.mkdir()
        with inside(self.repo):
            out = run("survey", str(other))
        self.assertNotIn("server_first", out)

    def test_a_folder_in_any_place_of_a_command_counts(self):
        with mock.patch("fivemforge.dev.session.start", side_effect=lambda *a, **k: {"ok": True}), \
                mock.patch("fivemforge.dev.session.where", return_value=(self.repo, "")):
            self.assertIn("server_first", run("dev", str(self.repo)))
            self.assertIn("server_first", run("dev", str(self.repo / "resources"), "shop"))
        self.assertIn("server_first", run("check", str(self.repo / "resources" / "[local]" / "shop")))
        self.assertIn("server_first", run("project", "init", str(self.repo)))

    def test_an_inner_settings_file_does_not_hide_the_server(self):
        inner = self.repo / "resources" / "[local]" / "shop"
        (inner / ".fivemforge.json").write_text('{"server_owned": []}', encoding="utf-8")
        self.assertTrue(looked.due(inner))

    def test_the_printed_path_survives_a_shell(self):
        for name, mark in (("rp(main)", '"'), ("rp$srv", "'"), ("rp`srv", "'"), ("bob's", '"'), ("bob's`srv", "")):
            odd = self.dir / name
            (odd / ".fivemforge").mkdir(parents=True)
            connections.write(odd, {"active": "a", "connections": {"a": {"host": "a.example", "base": "resources"}}})
            got = looked.due(odd)
            if not mark:        # no way to write it that every shell reads
                self.assertEqual((got["run"], got["in"]), ("fivemforge host sync --all", odd.resolve().as_posix()))
                continue
            word = got["run"].split(" --server ")[1]
            self.assertTrue(word.startswith(mark) and word.endswith(mark), word)

    def test_a_damaged_record_is_no_look(self):
        self.look()
        self.assertEqual(looked.due(self.repo), {})
        for damaged in ("{", "[]", '{"live": 5}', '{"live": {"when": "x"}}', '{"live": {"when": 1, "waiting": 5, "undecided": 7, "new": [3]}}'):
            (self.repo / ".fivemforge" / "looked.json").write_text(damaged, encoding="utf-8")
            with inside(self.repo):
                out = run("guide", "manifest", code=0)
            self.assertRegex(out.get("server_first", {}).get("why", ""), "never|hours ago", damaged)
            self.look()
            self.assertEqual(looked.due(self.repo), {}, damaged)

    def test_damaged_connections_are_said_and_no_command_is_named_that_cannot_work(self):
        for damaged in ("{", "[]", '{"connections": {"live": 5}}'):
            (self.repo / ".fivemforge" / "connections.json").write_text(damaged, encoding="utf-8")
            with inside(self.repo):
                out = run("plan", "add a police job", code=0)
            self.assertIn("connections.json", out.get("server_first", {}).get("do", ""), damaged)
            self.assertNotIn("run", out["server_first"])
            self.assertNotIn("host sync", out["next"])


class Conflicts(Project):
    """Both changed the same lines."""

    def conflict(self) -> None:
        self.edit(server_lua="return 2\n")
        self.put("server.lua", "return 7\n", self.far)
        self.look()
        self.assertIn("1 file", looked.due(self.repo)["why"])
        self.assertIn("--apply", looked.due(self.repo)["run"])
        self.look(apply=True)

    def test_after_an_apply_nothing_says_apply_again(self):
        self.conflict()
        got = looked.due(self.repo)
        self.assertIn("server.lua", got["why"])
        self.assertNotIn("run", got)
        self.assertIn("commit", got["do"])
        with inside(self.repo):
            out = run("plan", "add a police job")
        self.assertFalse(out["next"].startswith("fivemforge host sync"), out["next"])
        self.put("server.lua", "return 9\n")
        self.assertEqual(looked.due(self.repo), {}, "decided; `host push` still wants the commit")
        self.age(looked.STALE_HOURS + 1)
        self.assertNotIn("--apply", looked.due(self.repo)["run"])

    def test_what_was_resolved_by_hand_is_never_marked_again(self):
        self.conflict()
        marked = self.local("server.lua")
        self.assertIn(">>>>>>> server", marked)
        again = self.look(apply=True)
        self.assertEqual((again["conflicts"], self.local("server.lua")), ([SHOP + "server.lua"], marked), "no marks around marks")
        self.put("server.lua", "return 9\n")
        seen = self.look()
        self.assertEqual((seen["ok"], seen.get("conflicts")), (True, None))
        self.assertNotIn("--apply", seen["next"])
        self.assertEqual(looked.due(self.repo), {})
        self.look(apply=True)
        self.assertEqual(self.local("server.lua"), "return 9\n")
        with self.assertRaises(ForgeError) as e:
            self.push()
        self.assertIn("not committed", str(e.exception))
        self.commit()
        self.assertTrue(self.push()["ok"])
        self.assertEqual(self.on_server("server.lua"), "return 9\n")

    def test_marks_that_were_committed_are_not_applied_over(self):
        self.conflict()
        marked = self.local("server.lua")
        self.commit()
        seen = self.look()
        self.assertNotIn("host sync --all --apply\n", seen["next"] + "\n")
        self.assertIn("commit", seen["next"])
        self.look(apply=True)
        self.assertEqual(self.local("server.lua"), marked)
        with self.assertRaises(ForgeError) as e:
            self.push()
        self.assertNotIn("--apply", e.exception.next)

    def test_my_own_version_as_it_was_wants_a_word_and_not_marks(self):
        self.conflict()
        self.put("server.lua", "return 2\n")
        self.look()
        got = looked.due(self.repo)
        self.assertNotIn("run", got)
        self.assertIn("--keep", got["do"])
        self.look(apply=True, keep=[SHOP + "server.lua"])
        self.assertEqual((looked.due(self.repo), self.local("server.lua")), ({}, "return 2\n"))
        self.assertTrue(self.push()["ok"])

    def test_a_later_change_there_is_merged_with_what_was_decided(self):
        self.edit(server_lua="return 2\nlocal a\nlocal b\nlocal c\n")
        self.push()
        self.edit(server_lua="return 3\nlocal a\nlocal b\nlocal c\n")
        self.put("server.lua", "return 7\nlocal a\nlocal b\nlocal c\n", self.far)
        self.look(apply=True)
        self.put("server.lua", "return 9\nlocal a\nlocal b\nlocal c\n")
        self.put("server.lua", "return 7\nlocal a\nlocal b\nlocal his\n", self.far)
        self.look()
        self.assertIn("--apply", looked.due(self.repo)["run"])
        self.assertTrue(self.look(apply=True)["ok"])
        self.assertEqual(self.local("server.lua"), "return 9\nlocal a\nlocal b\nlocal his\n")

    def test_new_work_beside_an_open_decision_waits_for_it(self):
        self.conflict()
        self.put("fxmanifest.lua", "fx_version 'cerulean'\ngame 'gta5'\nserver_script 'server.lua'\nlua54 'yes'\n", self.far)
        self.look()
        self.assertNotIn("run", looked.due(self.repo))
        self.put("server.lua", "return 2\n")     # my version as it was: only a look knows what that means
        self.assertNotIn("--apply", looked.due(self.repo)["run"])

    def test_an_apply_without_all_is_known_too(self):
        self.edit(server_lua="return 2\n")
        self.put("server.lua", "return 7\n", self.far)
        self.look()
        self.sync(apply=True)
        self.assertNotIn("run", looked.due(self.repo))
        self.put("server.lua", "return 9\n")
        self.assertEqual(looked.due(self.repo), {})

    def test_what_is_no_text_is_decided_with_a_word(self):
        self.edit(**{"map.ymap": "a\0b"})
        self.push()
        self.edit(**{"map.ymap": "a\0c"})
        self.put("map.ymap", "a\0d", self.far)
        self.look(apply=True)
        self.assertIn("--accept", looked.due(self.repo)["do"])
        self.look(apply=True, accept=[SHOP + "map.ymap"])
        self.assertEqual(looked.due(self.repo), {})


class OnlyThere(Project):
    """Files of others that git does not know here."""

    def test_new_files_of_any_kind_are_named_and_nobody_is_told_to_copy_them(self):
        for name in ("new.lua", "stream/house.ymap", "data/prices.json"):
            self.put(name, "x", self.far)
        seen = self.look()
        self.assertEqual(seen["new_on_server"]["count"], 3)
        self.assertEqual(looked.due(self.repo), {}, "there is nothing to run")
        with inside(self.repo):
            out = run("plan", "add a police job")
            self.assertEqual(out["new_on_server"]["count"], 3)
            self.assertIn(SHOP + "stream/house.ymap", out["new_on_server"]["files"])
            self.assertNotIn("host sync", out["next"])
            self.assertNotIn("new_on_server", run("guide", "manifest"))
            self.age(looked.STALE_HOURS + 1)
            self.assertNotIn("new_on_server", run("plan", "add a police job"))
        self.assertNotIn("new_on_server", self.look(), "named once, known from then on")
        self.assertEqual(looked.due(self.repo), {})

    def test_a_second_look_does_not_forget_them(self):
        self.put("new.lua", "x", self.far)
        self.look()
        self.look()
        self.assertEqual(looked.news(self.repo)["files"], [SHOP + "new.lua"])

    def test_a_look_into_them_names_no_command_that_copies_them(self):
        self.put("new.lua", "x", self.far)
        self.look(include_untracked=True)
        self.assertEqual(looked.due(self.repo), {})

    def test_the_project_may_want_them(self):
        (self.repo / ".fivemforge.json").write_text('{"include_untracked": true}', encoding="utf-8")
        self.commit()
        self.put("new.lua", "x", self.far)
        self.look()
        self.assertIn("--all --apply", looked.due(self.repo)["run"])
        self.look(apply=True)
        self.assertEqual(looked.due(self.repo), {})
        self.assertNotIn("new_on_server", self.look(), "it lies here now")

    def test_an_ignored_file_that_changes_there_again_is_named_again(self):
        self.put(".gitignore", "own.lua\n")
        self.commit()
        self.put("own.lua", "one\n", self.far)
        self.look(include_untracked=True, apply=True)
        self.age(looked.STALE_HOURS + 1)
        self.assertNotIn("new_on_server", self.look())
        self.put("own.lua", "one\ntwo\n", self.far)
        self.assertEqual(self.look()["new_on_server"]["files"], [SHOP + "own.lua"])

    def test_what_belongs_to_the_server_is_not_named_and_not_copied(self):
        (self.repo / ".fivemforge.json").write_text('{"server_owned": ["*/data/live.json"]}', encoding="utf-8")
        self.commit()
        self.put("data/live.json", "{}", self.far)
        seen = self.look(include_untracked=True)
        self.assertNotIn("server_changed", seen)
        self.assertNotIn("new_on_server", seen)
        self.look(include_untracked=True, apply=True)
        self.assertFalse((self.repo / SHOP / "data").exists())
        self.assertEqual(looked.due(self.repo), {})

    def test_a_list_that_failed_is_no_whole_look(self):
        with mock.patch.object(host.Folder, "listing", side_effect=ForgeError("no list", "")):
            self.look()
            self.assertIn("list", looked.due(self.repo)["why"])
            self.assertTrue(looked.due(self.repo)["run"].startswith("fivemforge host sync --all"))
            self.look()     # this server gives no list: what can be seen was seen
            self.assertEqual(looked.due(self.repo), {})
            self.assertIn("list", looked.news(self.repo)["note"])
        self.look()
        self.assertEqual((looked.due(self.repo), looked.news(self.repo)), ({}, {}))


class WithPanel(Project):
    """The log of the panel names what was written since the last look."""

    def setUp(self):
        super().setUp()
        connections.write(self.repo, {"active": "live", "connections": {"live": {
            "host": "host.example", "user": "me", "base": "resources", "panel": "https://control.example", "panel_server": "1a2b3c4d", "panel_key": "k"}}})
        self.log: list[dict] = []

        def feed(cfg, cursor=None, full=False):
            new = [] if full else [e for e in self.log if cursor["timestamp"] < e["timestamp"]]
            newest = {"timestamp": self.log[-1]["timestamp"] if self.log else "2026-12-28T15:00:00+00:00", "ids": ["e"]}
            return {"ok": True, "entries": new, "newer": new, "pages": 1, "newest": newest, "boundary": True, "gap": False, "reason": ""}

        def inventory(cfg, base="/resources", timeout=15):
            top = self.far / "resources"
            return {"root": base, "files": [{"path": "/resources/" + p.relative_to(top).as_posix(), "is_file": True, "size": p.stat().st_size, "modified_at": ""}
                                            for p in top.rglob("*") if p.is_file()]}

        def download(cfg, path, timeout=20):
            p = self.far / path.lstrip("/")
            return p.read_bytes() if p.is_file() else None

        for name, fn in (("fetch_activity", feed), ("inventory", inventory), ("download_file", download)):
            patcher = mock.patch.object(panel, name, side_effect=fn)
            patcher.start()
            self.addCleanup(patcher.stop)

    def wrote(self, name: str, minute: int) -> None:
        self.log.append({"id": f"e{minute}", "event": "server:sftp.write", "properties": {"files": [f"/resources/[local]/shop/{name}"]},
                         "timestamp": f"2026-12-28T16:{minute:02}:00+00:00"})

    def test_a_look_through_the_log_does_not_forget_what_the_whole_look_saw(self):
        self.put("new.lua", "x", self.far)
        self.assertEqual(self.look()["activity"]["mode"], "full")
        again = self.look()
        self.assertEqual(again["activity"]["mode"], "incremental")
        self.assertEqual(again["new_on_server"]["files"], [SHOP + "new.lua"])

    def test_what_the_log_names_is_named_once(self):
        self.look()
        self.put("late.lua", "x", self.far)
        self.wrote("late.lua", 1)
        self.assertEqual(self.look()["new_on_server"]["files"], [SHOP + "late.lua"])
        self.age(looked.STALE_HOURS + 1)
        self.assertNotIn("new_on_server", self.look())
        self.assertNotIn("new_on_server", self.look(no_activity=True), "the whole list says nothing new about it")
        self.wrote("late.lua", 2)
        self.assertEqual(self.look()["new_on_server"]["files"], [SHOP + "late.lua"], "written again")

    def test_a_conflict_stays_decided_through_the_log(self):
        self.look()
        self.edit(server_lua="return 2\n")
        self.put("server.lua", "return 7\n", self.far)
        self.wrote("server.lua", 1)
        self.look(apply=True)
        self.put("server.lua", "return 9\n")
        for _ in range(2):
            seen = self.look()
            self.assertEqual((seen["activity"]["mode"], seen.get("conflicts")), ("incremental", None))
        self.look(apply=True)
        self.assertEqual(self.local("server.lua"), "return 9\n")


class SeveralServers(Project):
    PROFILES = {n: {"host": f"{n}.example", "user": "team", "base": "resources"} for n in ("dev", "live")}

    def shared(self, sftp: dict) -> None:
        (self.repo / ".fivemforge" / "connections.json").unlink(missing_ok=True)
        (self.repo / ".fivemforge.json").write_text(json.dumps({"sftp": sftp}), encoding="utf-8")

    def test_a_look_at_one_says_nothing_about_the_other(self):
        connections.write(self.repo, {"active": "", "connections": self.PROFILES})
        self.look(target="dev")
        got = looked.due(self.repo)
        self.assertIn("live", got["why"])
        self.assertTrue(got["run"].startswith("fivemforge host sync live --all"), got["run"])
        self.assertIn("active", got["or"])
        self.look(target="live")
        self.assertEqual(looked.due(self.repo), {})
        self.put("server.lua", "return 7\n", self.far)
        self.look(target="live")
        got = looked.due(self.repo)
        self.assertIn("live", got["why"])
        self.assertIn("host sync live --all --apply", got["run"])

    def test_nobody_has_connected_yet(self):
        """A fresh clone: only the shared address is there, and everybody signs in with an account of his own."""
        (self.repo / ".fivemforge" / "connections.json").unlink()
        self.assertEqual(looked.due(self.repo), {})
        self.shared({"host": "play.example.net", "base": "/resources"})
        self.assertRegex(looked.due(self.repo)["run"], r"^fivemforge host connect --user <.*>")
        self.shared(self.PROFILES)
        self.assertRegex(looked.due(self.repo)["run"], r"^fivemforge host connect <dev\|live>")
        with inside(self.repo):
            run("plan", "my friend edits files on the server too", "--start", ".")
            steps = self.jobs()
            self.assertTrue(steps[0]["run"].startswith("fivemforge host connect <dev|live>"), steps[0])
            self.assertTrue(steps[1]["run"].startswith("fivemforge host sync --all"), steps[1])
            run("host", "connect", "live", code=0)
            self.assertEqual(looked.due(self.repo)["run"], "fivemforge host sync --all", "one was chosen: only that counts")
            self.assertEqual(run("next")["now"]["run"], "fivemforge host sync --all")

    def test_who_looks_without_a_saved_connection_is_not_sent_back(self):
        self.shared(self.PROFILES["live"])
        self.look(target="", base="")
        self.assertEqual(looked.due(self.repo), {})
        self.age(looked.STALE_HOURS + 1)
        self.assertTrue(looked.due(self.repo)["run"].startswith("fivemforge host sync --all"))

    def test_the_steps_of_a_job_name_the_server(self):
        connections.write(self.repo, {"active": "", "connections": self.PROFILES})
        with inside(self.repo):
            run("plan", "my friend edits files on the server too", "--start", ".")
        syncs = [s["run"] for s in self.jobs() if "host sync" in s.get("run", "")]
        self.assertTrue(syncs and all(s.startswith("fivemforge host sync dev --all") for s in syncs), syncs)


class Steps(Project):
    def test_a_job_begins_with_the_look_once_and_asks_again_another_day(self):
        with inside(self.repo):
            run("plan", "upload my changes to the live server", "--start", ".")
            self.assertEqual(sum("host sync" in s.get("run", "") for s in self.jobs()), 1, self.jobs())
            run("plan", "add a police job", "--start", ".")
            self.assertIn("host sync --all", run("next")["next"])
            self.look()
            self.age(looked.STALE_HOURS + 1)
            out = run("next")
            self.assertIn("server_first", out)
            self.assertTrue(out["next"].startswith("fivemforge host sync --all"))

    def test_the_look_is_the_first_step_and_skips_nothing(self):
        for wish in ("change a file on a hosted server", "push changes live without restarting the server"):
            (self.repo / ".fivemforge-jobs.json").unlink(missing_ok=True)
            with inside(self.repo):
                run("plan", wish, "--start", ".")
                self.assertTrue(self.jobs()[0]["run"].startswith("fivemforge host sync"), (wish, self.jobs()[0]))
            jobs = {"current": 1, "jobs": [{"id": 1, "steps": self.jobs()[1:], "values": {}}]}
            job.tick(jobs, ["host", "sync", "--all"])
            self.assertEqual([s for s in jobs["jobs"][0]["steps"] if s.get("state") == "left out"], [], wish)

    def test_the_first_step_takes_in_what_was_found(self):
        self.put("server.lua", "return 7\n", self.far)
        self.look()
        with inside(self.repo):
            run("plan", "push changes live without restarting the server", "--start", ".")
        self.assertIn("--apply", self.jobs()[0]["run"])

    def test_a_look_closes_the_step_that_connects(self):
        (self.repo / ".fivemforge" / "connections.json").unlink()
        with inside(self.repo):
            run("plan", "upload my changes to the live server", "--start", ".")
            self.assertIn("host connect", self.jobs()[0]["run"])
            run("host", "sync", "me@host.example", "--base", "resources", "--all", code=0)
            self.assertIn("host sync", run("next")["now"]["run"])
            run("host", "sync", "--all", "--apply", code=0)
            self.assertNotRegex(str(run("next")["now"]), "host (connect|sync)")

    def test_a_plain_look_takes_nothing_in_and_a_conflict_is_a_look(self):
        jobs = {"current": 1, "jobs": [{"id": 1, "steps": [{"run": "fivemforge host sync --all --apply"}], "values": {}}]}
        job.tick(jobs, ["host", "sync", "--all"])
        self.assertFalse(jobs["jobs"][0]["steps"][0].get("state"))
        self.edit(server_lua="return 2\n")
        self.put("server.lua", "return 7\n", self.far)
        with inside(self.repo):
            run("plan", "my friend edits files on the server too", "--start", ".")
            run("host", "sync", "--all", code=1)
            self.assertEqual(self.jobs()[0].get("state"), "done")

    def test_a_job_below_the_project_names_it(self):
        with inside(self.repo / "resources"):
            run("plan", "upload my changes to the live server", "--start", ".")
            line = json.loads(Path(".fivemforge-jobs.json").read_text(encoding="utf-8"))["jobs"][0]["steps"][0]["run"]
        self.assertIn(f"--server {self.repo.resolve().as_posix()}", line)

    def test_after_connect_comes_the_look(self):
        with inside(self.repo):
            self.assertTrue(run("host", "connect", "you@host.example", "--base", "/resources", code=0)["next"].startswith("fivemforge host sync --all"))


if __name__ == "__main__":
    unittest.main()
