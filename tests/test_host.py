"""host: uploads that write down what they did, the way back, and changes of others. A folder of this PC plays the server, over the real SFTP
program; only the address is made up."""
from __future__ import annotations

import json
import shutil
import subprocess
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

from support import Temp, run

from fivemforge.server import deploys, hosted, push, rollback, sftp, sync, transfer, updates, way
from fivemforge.util import ForgeError

SHOP = "resources/[local]/shop/"


class Folder:
    """sftp.Remote without the program: a folder of this PC. The tests that are about the transfer itself use the real one."""

    def __init__(self, target="", *, port=22, test_dir=None, repo=None):
        self.root, self.run = Path(test_dir), mock.Mock(said=[])

    def __enter__(self):
        return self

    def __exit__(self, *_):
        pass

    def at(self, path: str) -> Path:
        return self.root / path.lstrip("/")

    def fetch(self, far, size=0):
        return {n: self.at(p).read_bytes() if self.at(p).is_file() else None for n, p in far.items()}, []

    def folders(self, paths, below):
        for p in paths:
            self.at(p).parent.mkdir(parents=True, exist_ok=True)
        return []

    def put(self, far, data):
        for n, p in far.items():
            self.at(p).write_bytes(data[n])
        return []

    def move(self, pairs):
        for a, b in pairs:
            self.at(a).rename(self.at(b))
        return []

    def listing(self, folder):
        return {f.relative_to(self.root).as_posix(): str(f.stat().st_size) for f in self.at(folder).rglob("*") if f.is_file()}


class Hosted(Temp):
    """A project with the tag `live`, and a server that holds exactly that."""
    REAL = False        # the SFTP program, about two seconds for an upload
    TEMPLATE: Path | None = None

    def setUp(self):
        super().setUp()
        if not shutil.which("git"):
            self.skipTest("git is needed")
        if self.REAL:
            try:
                sftp.client()
                sftp.test_server()
            except ForgeError as e:
                self.skipTest(str(e))
        self.repo, self.far = self.dir / "project", self.dir / "server"
        shutil.copytree(self.start(), self.repo)
        shutil.copytree(self.repo / "resources", self.far / "resources")
        real = sftp.Remote if self.REAL else Folder
        self.sign_ins = 0

        def there(target="", *, port=22, test_dir=None, repo=None):
            self.sign_ins += not test_dir
            return real(test_dir=test_dir or self.far, repo=None if not test_dir else repo)

        for module in (hosted, sftp, transfer):
            patcher = mock.patch.object(module, "Remote", there)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.here = {"target": "me@host.example", "base": "resources"}

    def start(self) -> Path:
        """The project as every test finds it, made once: git is slow to start on Windows."""
        if not Hosted.TEMPLATE:
            Hosted.TEMPLATE = Path(tempfile.mkdtemp(prefix="forge-test-host-"))
            unittest.addModuleCleanup(shutil.rmtree, Hosted.TEMPLATE, ignore_errors=True)
            unittest.addModuleCleanup(setattr, Hosted, "TEMPLATE", None)
            for args in (("init", "-q"), ("config", "user.email", "t@example.invalid"), ("config", "user.name", "Test"), ("config", "core.autocrlf", "false")):
                self.git(*args, at=Hosted.TEMPLATE)
            self.put("fxmanifest.lua", "fx_version 'cerulean'\ngame 'gta5'\nserver_script 'server.lua'\n", Hosted.TEMPLATE)
            self.put("server.lua", "return 1\n", Hosted.TEMPLATE)
            for args in (("add", "-A"), ("commit", "-q", "-m", "first"), ("tag", "live")):
                self.git(*args, at=Hosted.TEMPLATE)
        return Hosted.TEMPLATE

    def git(self, *args, at: Path | None = None) -> str:
        return subprocess.run(["git", "-C", str(at or self.repo), *args], check=True, capture_output=True).stdout.decode().strip()

    def put(self, name: str, text: str | None, at: Path | None = None) -> None:
        p = (at or self.repo) / SHOP / name
        if text is None:
            p.unlink()
            return
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(text.encode())

    def on_server(self, name: str) -> str | None:
        p = self.far / SHOP / name
        return p.read_text(encoding="utf-8") if p.is_file() else None

    def local(self, name: str) -> str:
        return (self.repo / SHOP / name).read_text(encoding="utf-8")

    def commit(self, text="change") -> None:
        self.git("add", "-A")
        self.git("commit", "-q", "-m", text)

    def edit(self, **files) -> None:
        for name, text in files.items():
            self.put(name.replace("_lua", ".lua"), text)
        self.commit()

    def push(self, **more) -> dict:
        return push.push(self.repo, **{**self.here, **more})

    def sync(self, **more) -> dict:
        return sync.sync(self.repo, **{**self.here, **more})

    def back(self, **more) -> dict:
        return rollback.rollback(self.repo, **{**self.here, **more})


class Transfer(Hosted):
    REAL = True

    def test_two_uploads_in_a_row_need_nothing_in_between(self):
        self.edit(server_lua="return 2\n")
        first = self.push()
        self.assertTrue(first["ok"], first)
        self.assertEqual(first["deployment"], 1)
        self.assertTrue(first["rehearsal"]["ok"])
        self.assertEqual(self.git("rev-parse", "live"), self.git("rev-parse", "HEAD"))
        self.edit(server_lua="return 3\n", more_lua="return 'more'\n")
        second = self.push()
        self.assertTrue(second["ok"], second)
        self.assertEqual((second["uploaded"], second["deployment"]), (2, 2))
        self.assertEqual((self.on_server("server.lua"), self.on_server("more.lua")), ("return 3\n", "return 'more'\n"))
        self.assertEqual(self.push()["files"], [])
        rows = run("host", "history", "--server", self.repo, code=0)["uploads"]
        self.assertEqual([r["n"] for r in rows], [2, 1])
        self.assertEqual(json.loads((self.repo / ".fivemforge/deployments/2.json").read_text())["count"], 2)
        self.assertEqual(self.git("status", "--porcelain"), "")

    def test_a_deleted_file_is_put_aside_not_deleted(self):
        self.edit(old_lua="return 'old'\n")
        self.push()
        self.put("old.lua", None)
        self.commit()
        r = self.push()
        self.assertTrue(r["ok"], r)
        self.assertEqual(r["removes"], [SHOP + "old.lua"])
        self.assertIsNone(self.on_server("old.lua"))
        self.assertEqual((self.far / "forge-removed/2/[local]/shop/old.lua").read_text(), "return 'old'\n")
        self.assertTrue(self.back()["ok"])
        self.assertEqual(self.on_server("old.lua"), "return 'old'\n")

    def test_back_to_the_last_and_to_the_first_state_byte_for_byte(self):
        start = {p.name: p.read_bytes() for p in (self.far / SHOP).iterdir()}
        self.edit(server_lua="return 2\n")
        self.push()
        self.edit(server_lua="return 3\n", new_lua="return 'new'\n")
        self.push()
        dry = self.back(dry_run=True)
        self.assertEqual((dry["takes_back"], self.on_server("server.lua")), ([2], "return 3\n"))
        one = self.back()
        self.assertTrue(one["ok"], one)
        self.assertEqual((self.on_server("server.lua"), self.on_server("new.lua")), ("return 2\n", None))
        self.assertIn("git revert", one["note"])
        plan = way.plan(self.repo)
        self.assertEqual((plan["files"], plan["changed"]), (2, [SHOP + "new.lua", SHOP + "server.lua"]))
        self.assertTrue(self.back(to=0)["ok"])
        self.assertEqual({p.name: p.read_bytes() for p in (self.far / SHOP).iterdir()}, start)
        self.assertEqual([r.kind for r in deploys.history(self.repo)], ["rollback", "rollback", "push", "push"])

    def test_no_right_to_put_files_aside_changes_nothing(self):
        self.edit(server_lua="return 2\n")
        self.push()
        self.put("server.lua", None)
        self.put("main.lua", "return 3\n")
        self.commit()
        (self.far / "forge-removed").write_text("a file where the folder should be")
        with self.assertRaises(ForgeError) as e:
            self.push()
        self.assertIn("NOTHING UPLOADED", str(e.exception))
        self.assertIn("--leave-removed", e.exception.fix)
        self.assertEqual((self.on_server("server.lua"), self.on_server("main.lua"), len(deploys.history(self.repo))), ("return 2\n", None, 1))


class Push(Hosted):
    def test_no_place_for_deleted_files_is_said_before_anything_is_written(self):
        self.put("server.lua", None)
        self.commit()
        with self.assertRaises(ForgeError) as e:
            transfer.aside_folder(".", 1)
        self.assertIn("--leave-removed", e.exception.fix)
        r = self.push(leave_removed=True)
        self.assertEqual(r["stays_on_the_server"], [SHOP + "server.lua"])
        self.assertEqual(self.on_server("server.lua"), "return 1\n")

    def test_a_change_on_the_server_stops_the_upload_and_a_dry_run_leaves_no_trace(self):
        self.edit(server_lua="return 2\n")
        before = self.git("for-each-ref")
        dry = self.push(dry_run=True)
        self.assertTrue(dry["dry_run"])
        self.assertEqual((self.sign_ins, self.git("for-each-ref")), (0, before))
        self.assertFalse((self.repo / ".fivemforge").exists(), "a dry run saves no address")
        self.put("server.lua", "return 99\n", self.far)
        r = self.push()
        self.assertFalse(r["ok"])
        self.assertEqual((r["uploaded"], r["foreign_changes"]), (0, [SHOP + "server.lua"]))
        self.assertIn("host sync", r["next"])
        self.assertEqual((self.on_server("server.lua"), self.git("rev-parse", "live")), ("return 99\n", self.git("rev-parse", "HEAD~1")))

    def test_line_ends_are_no_change_of_somebody_else(self):
        self.put("server.lua", "return 1\r\n", self.far)
        self.edit(server_lua="return 2\n")
        self.assertTrue(self.push()["ok"])
        self.assertEqual((self.far / SHOP / "server.lua").read_bytes(), b"return 2\n")

    def test_an_upload_that_breaks_off_is_written_down_and_can_be_taken_back(self):
        self.edit(server_lua="return 2\n", a_lua="return 'a'\n")
        real, calls = transfer.carry_out, []

        def broken(remote, job, there):
            calls.append(job)
            if len(calls) == 3:     # the first two are the rehearsal, there and back
                remote.put({SHOP + "a.lua": job.far[SHOP + "a.lua"]}, job.want)
                raise ForgeError("the SFTP session ended", "again")
            return real(remote, job, there)

        with mock.patch.object(transfer, "carry_out", broken):
            r = self.push()
        self.assertFalse(r["ok"])
        self.assertEqual(deploys.history(self.repo)[0].state, "unfinished")
        self.assertEqual(self.git("rev-parse", "live"), self.git("rev-parse", "HEAD~1"), "the bookmark names what is there for certain")
        again = self.push()
        self.assertTrue(again["ok"], again)
        self.assertTrue(self.back(to=0)["ok"])
        self.assertEqual((self.on_server("server.lua"), self.on_server("a.lua")), ("return 1\n", None))

    def test_a_second_server_has_its_own_bookmark(self):
        run("server", "connect", "me@host.example", "--server", self.repo, "--base", "resources", code=0)
        r = run("host", "connect", "me@test.example", "--server", self.repo, "--base", "resources", "--name", "test", code=0)
        self.assertEqual(r["active"], "host.example")
        self.edit(server_lua="return 2\n")
        self.assertTrue(self.push(target="test")["ok"])
        self.assertEqual(self.git("rev-parse", "forge/live/test"), self.git("rev-parse", "HEAD"))
        self.assertEqual(self.git("rev-parse", "live"), self.git("rev-parse", "HEAD~1"))


class Rollback(Hosted):
    def test_it_does_not_write_over_what_somebody_changed_since(self):
        self.edit(server_lua="return 2\n")
        self.push()
        self.put("server.lua", "return 50\n", self.far)
        r = self.back()
        self.assertFalse(r["ok"])
        self.assertEqual((r["changed_there"], self.on_server("server.lua")), ([SHOP + "server.lua"], "return 50\n"))
        self.assertTrue(self.back(force=True)["ok"])
        kept = self.git("show", f"forge/server/host-example:{SHOP}server.lua")
        self.assertEqual(kept, "return 50", "what was there is kept in git")

    def test_nothing_to_take_back_and_wrong_numbers(self):
        with self.assertRaises(ForgeError) as e:
            self.back()
        self.assertIn("nothing to take back", str(e.exception))
        self.edit(server_lua="return 2\n")
        self.push()
        with self.assertRaises(ForgeError):
            self.back(to=7)
        with self.assertRaises(ForgeError):
            self.back(to=1)

    def test_a_verdict_stands_in_the_history(self):
        self.edit(server_lua="return 2\n")
        self.push()
        self.assertEqual(run("host", "history", "--server", self.repo, code=0)["uploads"][0]["state"], "untested")
        r = run("host", "test", "bad", "--server", self.repo, code=0)
        self.assertEqual((r["upload"]["state"], "rollback" in r["next"]), ("bad", True))
        self.assertEqual(run("host", "history", "--server", self.repo, code=0)["uploads"][0]["state"], "bad")


class Around(Hosted):
    def test_plan_says_which_way_and_test_rehearses_without_a_server(self):
        self.edit(server_lua="return 2\n")
        r = run("host", "plan", "--server", self.repo, code=0)
        self.assertEqual((r["way"], r["resources"], r["restarts"]), ("live", ["shop"], ["shop"]))
        self.put("server.lua", None)
        self.put("main.lua", "return 2\n")
        self.commit()
        self.assertEqual(way.plan(self.repo)["way"], "stopped")
        t = way.rehearse(self.repo)
        self.assertEqual((t["ok"], t["way_back"], self.sign_ins), (True, "works", 0), t)
        self.assertEqual(self.on_server("server.lua"), "return 1\n")

    def test_pack_holds_the_changes_since_the_last_one(self):
        first = updates.pack(self.repo)
        self.assertEqual((first["number"], first["files"]), (1, 2))
        self.edit(server_lua="return 2\n", extra_lua="return 3\n")
        self.push()
        self.put("extra.lua", None)
        self.commit()
        self.push()
        got = updates.pack(self.repo, out=str(self.dir / "out"))
        with zipfile.ZipFile(got["archive"]) as z:
            self.assertEqual(z.namelist(), [SHOP + "server.lua"])
        key = "https://discord.com/api/webhooks/1234567890/" + "aB3" * 22
        self.edit(server_lua="return 5\n", hook_lua=f"return '{key}'\n")
        (self.repo / "NOTES.md").write_text("private")
        self.commit()
        self.push()
        got = updates.pack(self.repo)
        with zipfile.ZipFile(got["archive"]) as z:
            self.assertEqual(z.namelist(), [SHOP + "server.lua"], "no notes, no keys")
        self.assertEqual(list(got["left_out"]), [SHOP + "hook.lua"])
        self.assertEqual(updates.pack(self.repo)["files"], 0)
        self.edit(server_lua="return 4\n")
        self.assertEqual(updates.pack(self.repo)["files"], 0, "what is not on the server is not given away")

    def test_the_old_command_lines_still_work(self):
        self.edit(server_lua="return 2\n")
        r = run("server", "push", "--server", self.repo, "--base", "/resources", "--dry-run", code=0)
        self.assertEqual((r["files"], r["renamed_to"]), ([SHOP + "server.lua"], "fivemforge host push"))
        r = run("server", "deploy-plan", self.repo, "--since", "live", code=0)
        self.assertEqual((r["changed"], r["renamed_to"]), ([SHOP + "server.lua"], "fivemforge host plan"))


class Pieces(unittest.TestCase):
    def test_bases(self):
        self.assertEqual(transfer.aside_folder("/a/resources", 3), "/a/forge-removed/3")
        self.assertEqual(transfer.aside_folder("/resources", 3), "/forge-removed/3")
        self.assertEqual(transfer.aside_folder("resources", 3), "forge-removed/3")


if __name__ == "__main__":
    unittest.main()
