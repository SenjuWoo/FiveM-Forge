"""Git and a disposable SFTP server. No credentials or running game required."""
import json
import threading
import time
from pathlib import Path
from unittest.mock import patch

import test_mailbox as fixture
from support import Temp, run

from fivemforge.server import changes, mailbox, mailqueue, way
from fivemforge.util import ForgeError


class LiveUpdate(Temp):
    _git = fixture.MailboxSftpRehearsal._git
    _make_repo = fixture.MailboxSftpRehearsal._make_repo

    def setUp(self):
        super().setUp()
        self.repo, self.remote = self._make_repo()
        self.shop = self.repo / "resources/[local]/shop"
        self.there = self.remote / "resources/[local]/shop"
        self.original = (self.there / "server.lua").read_bytes()
        self.resource_file = "resources/[local]/shop/server.lua"

    def edit(self, body="return 2\n"):
        (self.shop / "server.lua").write_bytes(body.encode())
        self.commit()

    def commit(self):
        self._git(self.repo, "add", "--", "resources")
        self._git(self.repo, "commit", "-m", "change")

    def session(self):
        client = mailbox.MailboxSession(base="resources", test_dir=str(self.remote), repo=self.repo, poll_s=0.025)
        self.addCleanup(client.close)
        return client

    def profile(self, **data):
        (self.repo / ".fivemforge.json").write_text(json.dumps(data), encoding="utf-8")

    def test_no_changes_is_plain_json_including_the_queue(self):
        m = self.session()
        result = m.push_live(self.repo)
        self.assertNotIn("ch", result)
        self.assertNotIn("far", result)
        self.assertEqual(json.loads(json.dumps(result))["uploaded"], 0)
        queue = self.dir / "queue"
        self.write("queue/in/one.json", '{"op":"push"}')
        m.serve_queue(queue, repo_dir=self.repo, max_jobs=1)
        self.assertEqual(json.loads((queue / "out/one.json").read_text())["uploaded"], 0)

    def test_replacing_an_existing_asset_refreshes_in_both_plans(self):
        sound = self.shop / "sfx/effect.awc"
        sound.parent.mkdir()
        sound.write_bytes(b"old")
        self.commit()
        sound.write_bytes(b"new")
        self.commit()
        info = way.plan(self.repo, since="HEAD~1")
        dry = mailbox.push_live(self.repo, since="HEAD~1", base="resources", dry_run=True)
        self.assertTrue(dry["needs_refresh"] and dry["needs_empty_server"])
        self.assertIn("nobody is online", info["steps"][1])
        self.assertIn("--since HEAD~1", info["steps"][2])
        self.assertIn("preflight", info["next"], "a sound nobody has heard in the game yet")

    def test_transitive_dependents_follow_providers_and_respect_full_restart(self):
        self.edit()
        self.profile(co_dependents={"shop": ["z_menu"], "Z_MENU": ["a_screen", "SHOP"], "a_screen": ["z_menu"]},
                     full_restart_resources=["A_SCREEN"])
        self.assertEqual(changes.co_dependents_for(self.repo, ["shop"]), ["z_menu", "a_screen"])
        plan = way.plan(self.repo, since="live")
        self.assertEqual(plan["way"], "stopped")
        self.assertIn("a_screen", str(plan["why"]))
        with self.assertRaisesRegex(ForgeError, "a_screen"):
            mailbox.push_live(self.repo, base="resources", dry_run=True)
        with self.assertRaisesRegex(ForgeError, "a_screen"):
            self.session().reload_resources(["shop"], repo_dir=self.repo, timeout=0.01)

    def test_remote_compare_classifies_only_delta_never_uploads_or_reloads(self):
        (self.shop / "added.lua").write_bytes(b"return 8")
        self.edit()
        m = self.session()
        with patch.object(m, "call", side_effect=AssertionError("contacted bridge")):
            first = m.compare(self.repo)
            self.assertEqual(first["counts"]["pending"], 2)
            self.assertTrue(first["ok"])
            (self.there / "server.lua").write_bytes(b"other edit")
            conflict = m.compare(self.repo)
            self.assertFalse(conflict["ok"])
            self.assertEqual(conflict["foreign_changes"], [self.resource_file])
            self.assertNotIn("other edit", json.dumps(conflict))
            self.assertEqual((self.there / "server.lua").read_bytes(), b"other edit")
            (self.there / "server.lua").unlink()
            self.assertEqual(m.compare(self.repo)["not_on_the_server"], [self.resource_file])
            (self.there / "server.lua").write_bytes(b"return 2\n")
            self.assertEqual(m.compare(self.repo)["counts"]["matching"], 1)
            self.assertFalse((self.there / "added.lua").exists())

    def test_queued_compare_and_cli_agree_without_a_bridge(self):
        self.edit()
        checked = run("server", "mailbox", "compare", "--test", self.remote, "--server", self.repo, "--base", "resources", code=0)
        self.write("queue/in/check.json", '{"op":"compare"}')
        m = self.session()
        m.serve_queue(self.dir / "queue", repo_dir=self.repo, max_jobs=1)
        data = json.loads((self.dir / "queue/out/check.json").read_text())
        self.assertEqual(checked["counts"], data["counts"])
        self.assertEqual(data["pending"], [self.resource_file])
        self.assertFalse((self.remote / "resources/forge-mailbox/request.json").exists())

    def test_readback_failure_restores_successful_writes_but_leaves_concurrent_edit(self):
        self.edit()
        (self.shop / "fxmanifest.lua").write_bytes(b"game 'gta5'\n")
        self.commit()
        m = self.session()
        send = m._upload_and_verify
        foreign = self.there / "fxmanifest.lua"
        calls = []

        def raced(far, want, before):
            wrong = send(far, want, before)
            calls.append(sorted(far))
            if len(calls) == 1:
                foreign.write_bytes(b"changed during transfer")
                return ["resources/[local]/shop/fxmanifest.lua"]
            return wrong

        with patch.object(m, "_upload_and_verify", side_effect=raced), patch.object(m, "call", return_value={"ok": True, "result": {"players": 0}}) as call:
            result = m.push_live(self.repo)
        self.assertFalse(result["ok"])
        self.assertEqual((self.there / "server.lua").read_bytes(), self.original)
        self.assertEqual(foreign.read_bytes(), b"changed during transfer")
        self.assertFalse(result["rolled_back"])
        self.assertIn("resources/[local]/shop/fxmanifest.lua", result["recovery_needed"])
        self.assertEqual([c.args[0] for c in call.call_args_list], ["status"])

    def test_failed_reload_restores_the_actual_pre_push_bytes(self):
        self.edit()
        (self.there / "server.lua").write_bytes(b"other edit")
        m = self.session()
        self.assertIn("did not count", m.push_live(self.repo, force=True, wait_ms=0)["force"])     # nobody had seen that edit yet
        self.assertEqual((self.there / "server.lua").read_bytes(), b"other edit")
        with patch.object(m, "call", side_effect=[{"ok": False}, {"ok": True}]):
            result = m.push_live(self.repo, force=True, wait_ms=0)
        self.assertFalse(result["ok"])
        self.assertTrue(result["rolled_back"])
        self.assertEqual((self.there / "server.lua").read_bytes(), b"other edit")

    def test_a_change_beside_a_live_upload_stops_it(self):
        self.edit()
        (self.there / "fxmanifest.lua").write_bytes((self.there / "fxmanifest.lua").read_bytes() + b"server_script 'his.lua'\n")
        m = self.session()
        with patch.object(m, "call", side_effect=AssertionError("nothing may restart")):
            result = m.push_live(self.repo, wait_ms=0)
        self.assertEqual((False, ["resources/[local]/shop/fxmanifest.lua"]), (result["ok"], result["beside_yours"]))
        self.assertEqual((self.there / "server.lua").read_bytes(), self.original)

    def test_failed_rollback_reload_is_never_a_success(self):
        self.edit()
        m = self.session()
        with patch.object(m, "call", return_value={"ok": False, "error": "did not start"}):
            result = m.push_live(self.repo, wait_ms=0)
        self.assertFalse(result["rolled_back"])
        self.assertTrue(result["files_restored"])
        self.assertEqual((self.there / "server.lua").read_bytes(), self.original)

    def test_one_authenticated_session_for_cli_compare_push_and_recheck(self):
        self.edit()
        m = self.session()
        q = self.dir / "agent queue"
        session = threading.Thread(target=m.serve_queue, args=(q,), kwargs={"max_jobs": 3, "idle_timeout": 30}, daemon=True)
        with patch.object(m, "call", return_value={"ok": True, "result": {"restarted": ["shop"]}}) as call:
            session.start()
            try:
                deadline = time.monotonic() + 4
                while not (q / "busy.lock").is_file() and time.monotonic() < deadline:
                    time.sleep(0.01)
                opts = ["--server", self.repo, "--queue", q, "--wait", "8"]
                got = run("server", "mailbox", "compare", *opts, code=0)
                self.assertEqual(got["counts"]["pending"], 1)
                dry = run("server", "mailbox", "push", *opts, "--dry-run", code=0)
                self.assertEqual(dry["to_commit"], got["to_commit"])
                self.assertEqual((self.there / "server.lua").read_bytes(), self.original)
                sent = run("server", "mailbox", "push", *opts, "--if-head", got["to_commit"], code=0)
                self.assertEqual(sent["uploaded"], 1)
                done = run("server", "mailbox", "compare", *opts, code=0)
                self.assertEqual(done["counts"]["matching"], 1)
                self.assertEqual([c.args[0] for c in call.call_args_list], ["reload"])
            finally:
                (q / "stop").touch()
                session.join(5)
        self.assertFalse(session.is_alive())
        self.assertFalse((q / "busy.lock").exists())
        self.assertEqual(len(list((q / "out").glob("*.json"))), 3)

    def test_the_last_answer_counts_when_the_session_ends_right_behind_it(self):
        for d in ("in", "out"):
            (self.dir / "q" / d).mkdir(parents=True)
        lock = self.write("q/busy.lock", "pid=1 started=1 session=abc\n")
        plain, asked = Path.is_file, []

        def is_file(path):
            if path.parent.name != "out" or asked:
                return plain(path)
            asked.append(path)  # not there yet; a moment later it is, and the session has gone
            path.write_text(json.dumps({"ok": True, "job_id": path.stem}), encoding="utf-8")
            lock.unlink()
            return False

        with patch.object(Path, "is_file", is_file):
            self.assertTrue(mailqueue.submit(self.dir / "q", {"op": "status"}, wait=5)["ok"])

    def test_a_session_that_is_just_beginning_is_waited_for(self):
        for d in ("in", "out"):
            (self.dir / "q" / d).mkdir(parents=True)
        lock = self.write("q/busy.lock", "")
        late = threading.Timer(0.3, lambda: lock.write_text("pid=1 started=1 session=abc\n", encoding="utf-8"))
        late.start()
        self.addCleanup(late.join)
        with self.assertRaises(ForgeError) as e:
            mailqueue.submit(self.dir / "q", {"op": "status"}, wait=1)
        self.assertIn("no confirmed result", str(e.exception))      # asked, only nobody answers here
        lock.write_text("pid=1\n", encoding="utf-8")
        with self.assertRaises(ForgeError) as e:
            mailqueue.submit(self.dir / "q", {"op": "status"}, wait=0.2)
        self.assertIn("predates", str(e.exception))

    def test_moved_head_and_late_queue_jobs_cannot_deploy(self):
        self.edit()
        sha = self._git(self.repo, "rev-parse", "HEAD").strip()
        self.edit("return 3\n")
        q = self.dir / "queue"
        self.write("queue/in/stale.json", json.dumps({"op": "push", "if_head": sha}))
        self.write("queue/in/late.json", json.dumps({"op": "push", "expires": time.time() - 1}))
        self.write("queue/in/invalid.json", '{"op":"push","force":"false"}')
        self.write("queue/in/empty.json", '[]')
        m = self.session()
        with patch.object(m, "call", side_effect=AssertionError("should not contact the bridge")):
            m.serve_queue(q, repo_dir=self.repo, max_jobs=4)
        self.assertEqual((self.there / "server.lua").read_bytes(), self.original)
        for name, reason in (("stale", "HEAD"), ("late", "expired"), ("invalid", "boolean"), ("empty", "object")):
            result = json.loads((q / f"out/{name}.json").read_text())
            self.assertFalse(result["ok"])
            self.assertIn(reason, result["error"])
        err = run("server", "mailbox", "push", "--server", self.repo, "--if-head", sha, "--base", "resources", "--test", self.remote, code=2)
        self.assertIn("HEAD", err["error"])
        self.assertEqual((self.there / "server.lua").read_bytes(), self.original)

    def test_pinned_files_even_when_a_commit_lands_during_sftp(self):
        self.edit()
        m = self.session()
        fetch = m._fetch_many

        asked = []

        def concurrent(far, size=0):
            asked.append(far)
            if len(asked) == 1:
                self.edit("return 3\n")
            return fetch(far, size)

        with patch.object(m, "_fetch_many", side_effect=concurrent), patch.object(m, "call", return_value={"ok": True}):
            result = m.push_live(self.repo)
        self.assertEqual(result["to_commit"], self._git(self.repo, "rev-parse", "HEAD~1").strip())
        self.assertEqual((self.there / "server.lua").read_bytes(), b"return 2\n")

    def test_timeout_and_late_join_cannot_report_success(self):
        self.edit()
        m = self.session()
        with patch.object(m, "call", side_effect=ForgeError("timeout")) as call:
            out = m.push_live(self.repo)
        self.assertFalse(out["ok"])
        self.assertEqual(out["running_state"], "unknown")
        self.assertEqual(call.call_count, 1)
        (self.shop / "sample.awc").write_bytes(b"bank")
        self.commit()
        with patch.object(m, "call", return_value={"ok": True, "result": {"players": 1}}):
            out = m.push_live(self.repo, force=True)
        self.assertEqual(out["uploaded"], 0)
        self.assertFalse((self.there / "sample.awc").exists())
        with patch.object(m, "call", side_effect=[{"ok": True, "result": {"players": 0, "empty_guard": True}},
                                                  {"ok": False, "result": {"skipped": True, "errors": ["joined"]}}]) as call:
            out = m.push_live(self.repo)
        self.assertFalse(out["ok"])
        self.assertTrue(call.call_args.args[1]["require_empty"])
        self.assertIn("resources/[local]/shop/sample.awc", out["recovery_needed"])

    def test_old_bridge_checks_again_after_transfer_and_missing_permission_stops_before_it(self):
        bank = self.shop / "sound.awc"
        original = b"bank1"
        bank.write_bytes(original)
        (self.there / bank.name).write_bytes(original)
        self.commit()
        bank.write_bytes(b"bank2")
        self.commit()
        m = self.session()
        with patch.object(m, "call", return_value={"ok": True, "result": {"players": 0, "can_refresh": False}}):
            result = m.push_live(self.repo, since="HEAD~1")
        self.assertEqual(result["uploaded"], 0)
        self.assertEqual((self.there / bank.name).read_bytes(), original)
        with patch.object(m, "call", side_effect=[{"ok": True, "result": {"players": 0}},
                                                  {"ok": True, "result": {"players": 1}}]) as call:
            result = m.push_live(self.repo, since="HEAD~1")
        self.assertFalse(result["ok"])
        self.assertTrue(result["rolled_back"])
        self.assertEqual([c.args[0] for c in call.call_args_list], ["status", "status"])
        self.assertEqual((self.there / bank.name).read_bytes(), original)

    def test_changed_checkout_and_ignored_files_are_not_part_of_the_upload(self):
        self.edit()
        self.profile(server_owned=["*/live.json"])
        (self.shop / "live.json").write_bytes(b"{}")
        self.commit()
        (self.shop / "fxmanifest.lua").unlink()
        (self.shop / "server.lua").write_bytes(b"uncommitted")
        dry = mailbox.push_live(self.repo, base="resources", dry_run=True)
        self.assertEqual(dry["files"], [self.resource_file])
        self.assertEqual(dry["blocked_server_owned"], ["resources/[local]/shop/live.json"])
        self.assertIn(self.resource_file, dry["not_committed"])
        working = way.plan(self.repo, since="working")
        self.assertNotIn("way", working)
        self.assertIn("git add", working["next"])

    def test_lots_of_paths_do_not_expand_the_summary(self):
        for i in range(130):
            (self.shop / (str(i) + "x" * 103 + ".lua")).write_bytes(b"return 2")
        self.commit()
        for out in (way.plan(self.repo, since="live"),
                    mailbox.push_live(self.repo, base="resources", dry_run=True),
                    self.session().compare(self.repo)):
            self.assertLess(len(json.dumps(out).encode()), 8000)
        self.assertEqual(len(mailbox.push_live(self.repo, base="resources", dry_run=True, full=True)["files"]), 130)
