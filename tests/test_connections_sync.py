"""Saved SFTP connections and `host sync`: auto-filled logins and bringing server-side edits back with a 3-way merge."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from support import Temp, run

from fivemforge.server import connecting, connections, sftp
from fivemforge.server import sync as ssync
from fivemforge.util import ForgeError


class Connections(Temp):
    def setUp(self):
        super().setUp()
        self.ssh = self.dir / "ssh_config"
        self.ssh.write_text("", encoding="utf-8")
        patcher = mock.patch.dict(os.environ, {"FIVEMFORGE_SSH_CONFIG": str(self.ssh)})
        patcher.start()
        self.addCleanup(patcher.stop)

    def _repo(self, sftp=None, name: str = "repo") -> Path:
        repo = self.dir / name
        repo.mkdir()
        cfg = {"server_owned": ["*/calibration.json"]}
        if sftp is not None:
            cfg["sftp"] = sftp
        (repo / ".fivemforge.json").write_text(json.dumps(cfg) + "\n", encoding="utf-8", newline="\n")
        return repo

    def test_connect_fills_user_port_and_hostname_from_ssh_config(self):
        self.ssh.write_text(
            "Host gamebox\n    HostName 198.51.100.7\n    User alice\n    Port 2222\n",
            encoding="utf-8",
        )
        repo = self._repo()
        r = run("server", "connect", "gamebox", "--server", repo, "--base", "/srv/resources", "--note", "Bob's live", code=0)
        self.assertEqual(r["connection"], "gamebox")
        self.assertEqual(r["target"], "alice@gamebox")
        self.assertEqual(r["user"], "alice")
        self.assertEqual(r["port"], 2222)
        self.assertEqual(r["hostname"], "198.51.100.7")
        self.assertEqual(r["base"], "/srv/resources")
        self.assertEqual(r["active"], "gamebox")
        listed = run("server", "connections", "--server", repo, code=0)
        self.assertEqual(listed["active"], "gamebox")
        row = listed["connections"][0]
        self.assertEqual((row["name"], row["user"], row["port"], row["hostname"]), ("gamebox", "alice", 2222, "198.51.100.7"))
        self.assertEqual(row["note"], "Bob's live")
        data = json.loads((repo / ".fivemforge" / "connections.json").read_text(encoding="utf-8"))
        self.assertEqual(data["connections"]["gamebox"]["base"], "/srv/resources")
        # named second login stays usable beside the active one
        r2 = run("server", "connect", "198.51.100.9", "--user", "bob", "--name", "staging", "--server", repo,
                 "--base", "resources", "--default", code=0)
        self.assertEqual((r2["connection"], r2["active"]), ("staging", "staging"))
        got = connections.resolve(repo, "gamebox")
        self.assertEqual((got["target"], got["port"], got["base"]), ("alice@gamebox", 2222, "/srv/resources"))
        got = connections.resolve(repo, "")
        self.assertEqual((got["target"], got["port"], got["base"], got["name"]), ("bob@198.51.100.9", 22, "resources", "staging"))

    def test_shared_sftp_block_and_os_account_and_named_profiles(self):
        repo = self._repo(sftp={"host": "203.0.113.5", "port": 2244, "base": "/srv/resources"})
        with mock.patch.object(connecting.getpass, "getuser", return_value="localdev"):
            r = run("server", "connect", "--server", repo, code=0)
        self.assertEqual((r["host"], r["user"], r["port"], r["base"]), ("203.0.113.5", "localdev", 2244, "/srv/resources"))
        self.assertTrue(any("localdev" in n for n in r["notes"]), r.get("notes"))
        repo2 = self._repo(sftp={
            "prod": {"host": "prod.example.net", "user": "team", "port": 2200, "base": "/resources",
                     "info": "http://prod.example.net:30120/dynamic.json"},
            "stage": {"host": "stage.example.net", "user": "team", "base": "/srv/resources"},
        }, name="repo2")
        r2 = run("server", "connect", "stage", "--user", "bob", "--server", repo2, code=0)
        self.assertEqual((r2["connection"], r2["host"], r2["user"], r2["base"]), ("stage", "stage.example.net", "bob", "/srv/resources"))
        r3 = run("server", "connect", "prod", "--server", repo2, code=0)
        self.assertEqual(r3["info"], "http://prod.example.net:30120/dynamic.json")
        self.assertEqual(connections.resolve(repo2, "prod")["target"], "team@prod.example.net")
        bad = run("server", "connect", "--server", repo2, code=2)
        self.assertFalse(bad["ok"])

    def test_switch_disconnect_and_missing_connection_error(self):
        repo = self._repo()
        run("server", "connect", "alice@a.example.net", "--server", repo, "--base", "/resources", code=0)
        run("server", "connect", "bob@b.example.net", "--server", repo, "--base", "/resources", "--name", "b", "--default", code=0)
        self.assertEqual(connections.resolve(repo, "")["name"], "b")
        gone = run("server", "disconnect", "b", "--server", repo, code=0)
        self.assertEqual((gone["removed"], gone["active"], gone["connections"]), ("b", "a.example.net", ["a.example.net"]))
        bad = run("server", "disconnect", "nope", "--server", repo, code=2)
        self.assertFalse(bad["ok"])
        empty = self._repo(name="empty")
        (empty / ".fivemforge.json").unlink()
        missing = run("server", "push", "--server", empty, code=2)
        self.assertIn("no saved SFTP connection", missing["error"])

    def test_a_dry_run_saves_no_address(self):
        repo = self._repo()
        self._init_git(repo)
        r = run("server", "push", "alice@127.0.0.1:2222", "--server", repo, "--base", "resources", "--since", "live", "--dry-run", code=0)
        self.assertEqual(r["files"], ["resources/[local]/shop/server.lua"])
        self.assertFalse((repo / ".fivemforge/connections.json").exists())
        connections.remember(repo, {**connections.parse_address("alice@127.0.0.1:2222"), "target": "alice@127.0.0.1", "base": "resources"})
        got = connections.resolve(repo, "")
        self.assertEqual((got["name"], got["target"], got["port"], got["base"]), ("127.0.0.1", "alice@127.0.0.1", 2222, "resources"))
        r2 = run("server", "push", "--server", repo, "--since", "live", "--dry-run", code=0)
        self.assertEqual(r2["connection"], "127.0.0.1")
        self.assertEqual(r2["files"], ["resources/[local]/shop/server.lua"])

    def _init_git(self, repo: Path) -> None:
        git = shutil.which("git")
        self.assertIsNotNone(git)

        def g(*args):
            subprocess.run([git, "-C", str(repo), *args], capture_output=True, text=True, check=True)

        g("init")
        g("config", "user.email", "t@example.invalid")
        g("config", "user.name", "Test")
        g("config", "core.autocrlf", "false")
        shop = repo / "resources" / "[local]" / "shop"
        shop.mkdir(parents=True)
        (shop / "fxmanifest.lua").write_text("fx_version 'cerulean'\ngame 'gta5'\nserver_script 'server.lua'\n", encoding="utf-8", newline="\n")
        (shop / "server.lua").write_text("return 1\n", encoding="utf-8", newline="\n")
        g("add", "-A")
        g("commit", "-m", "v1")
        g("tag", "live")
        (shop / "server.lua").write_text("return 2\n", encoding="utf-8", newline="\n")
        g("add", "-A")
        g("commit", "-m", "v2")


@unittest.skipUnless(shutil.which("git"), "git is needed for sync")
class SyncRehearsal(Temp):
    def setUp(self):
        super().setUp()
        try:
            sftp.client()
            sftp.test_server()
        except ForgeError as e:
            self.skipTest(str(e))
        self.ssh = self.dir / "ssh_config"
        self.ssh.write_text("", encoding="utf-8")
        patcher = mock.patch.dict(os.environ, {"FIVEMFORGE_SSH_CONFIG": str(self.ssh)})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.repo = self._init_repo()
        self.remote = Path(tempfile.mkdtemp(prefix="forge-sync-remote-"))
        self.addCleanup(shutil.rmtree, self.remote, ignore_errors=True)
        self.shop = self.remote / "resources" / "[local]" / "shop"
        self.shop.mkdir(parents=True)
        for name, text in {
            "server.lua": "return 99\n",       # both changed: conflicts with ours "return 2"
            "config.lua": "a = 1\nmid1 = 1\nmid2 = 1\nmid3 = 1\nb = 2\n",  # clean 3-way merge: ours changed a, server changed b
            "shared.lua": "x = 2\n",           # same as ours: already in sync
            "pending.lua": "p = 1\n",          # ours changed, server still at baseline
            "untouched.lua": "u = 2\n",        # server-only change, outside --since
            "calibration.json": '{"v": 9}\n',  # server_owned: ignored
        }.items():
            (self.shop / name).write_text(text, encoding="utf-8", newline="\n")

    def _init_repo(self) -> Path:
        repo = self.dir / "repo"
        repo.mkdir()
        git = shutil.which("git")

        def g(*args):
            subprocess.run([git, "-C", str(repo), *args], capture_output=True, text=True, check=True)

        def w(path: Path, text: str) -> None:
            path.write_text(text, encoding="utf-8", newline="\n")

        g("init")
        g("config", "user.email", "t@example.invalid")
        g("config", "user.name", "Test")
        g("config", "core.autocrlf", "false")
        w(repo / ".fivemforge.json", '{"server_owned": ["*/calibration.json"]}\n')
        shop = repo / "resources" / "[local]" / "shop"
        shop.mkdir(parents=True)
        w(shop / "fxmanifest.lua", "fx_version 'cerulean'\ngame 'gta5'\nserver_script 'server.lua'\nshared_script 'config.lua'\n")
        w(shop / "server.lua", "return 1\n")
        w(shop / "config.lua", "a = 1\nmid1 = 1\nmid2 = 1\nmid3 = 1\nb = 1\n")
        w(shop / "shared.lua", "x = 1\n")
        w(shop / "pending.lua", "p = 1\n")
        w(shop / "untouched.lua", "u = 1\n")
        w(shop / "gone.lua", "g = 1\n")
        w(shop / "calibration.json", '{"v": 1}\n')
        g("add", "-A")
        g("commit", "-m", "v1")
        g("tag", "live")
        w(shop / "server.lua", "return 2\n")
        w(shop / "config.lua", "a = 2\nmid1 = 1\nmid2 = 1\nmid3 = 1\nb = 1\n")
        w(shop / "shared.lua", "x = 2\n")
        w(shop / "pending.lua", "p = 2\n")
        w(shop / "gone.lua", "g = 2\n")
        w(shop / "extra.lua", "return 3\n")
        w(shop / "calibration.json", '{"v": 2}\n')
        g("add", "-A")
        g("commit", "-m", "v2")
        return repo

    def test_sync_reports_every_class_and_all_mode_adds_untouched_server_edits(self):
        r = ssync.sync(self.repo, base="resources", since="live", test_dir=str(self.remote), full=True)
        self.assertFalse(r["ok"])
        self.assertEqual(r["_exit"] if "_exit" in r else r["exit"], 1)
        self.assertEqual(r["same"], ["resources/[local]/shop/shared.lua"])
        self.assertEqual(r["local_changed"], ["resources/[local]/shop/pending.lua"])
        self.assertEqual(r["merged_clean"], ["resources/[local]/shop/config.lua"])
        self.assertEqual(r["conflicts"], ["resources/[local]/shop/server.lua"])
        self.assertEqual(r["only_local"], ["resources/[local]/shop/extra.lua"])
        self.assertEqual(r["missing_on_server"], ["resources/[local]/shop/gone.lua"])
        self.assertNotIn("server_changed", r)
        self.assertEqual((self.shop / "server.lua").read_text(encoding="utf-8"), "return 99\n", "dry run writes nothing")
        full = ssync.sync(self.repo, base="resources", since="live", test_dir=str(self.remote), all_files=True)
        self.assertEqual(full["server_changed"], ["resources/[local]/shop/untouched.lua"])
        self.assertEqual(full["conflicts"], ["resources/[local]/shop/server.lua"])

    def test_sync_apply_writes_clean_merge_markers_backups_and_server_copies(self):
        r = ssync.sync(self.repo, base="resources", since="live", test_dir=str(self.remote), apply=True)
        self.assertEqual(r["applied"], 2)
        self.assertFalse(r["ok"])
        self.assertEqual(r["exit"], 1)
        shop = self.repo / "resources" / "[local]" / "shop"
        self.assertEqual((shop / "config.lua").read_text(encoding="utf-8"), "a = 2\nmid1 = 1\nmid2 = 1\nmid3 = 1\nb = 2\n")
        merged = (shop / "server.lua").read_text(encoding="utf-8")
        self.assertIn("<<<<<<< local", merged)
        self.assertIn("return 2", merged)
        self.assertIn("return 99", merged)
        self.assertIn(">>>>>>> server", merged)
        backup = Path(r["backup"])
        self.assertEqual((backup / "resources/[local]/shop/config.lua").read_text(encoding="utf-8"), "a = 2\nmid1 = 1\nmid2 = 1\nmid3 = 1\nb = 1\n")
        self.assertEqual((backup / "resources/[local]/shop/server.lua").read_text(encoding="utf-8"), "return 2\n")
        copies = Path(r["server_copies"])
        self.assertEqual((copies / "resources/[local]/shop/server.lua").read_text(encoding="utf-8"), "return 99\n")
        # untouched local-only and server-only files stay as they were
        self.assertEqual((shop / "extra.lua").read_text(encoding="utf-8"), "return 3\n")
        self.assertEqual((shop / "pending.lua").read_text(encoding="utf-8"), "p = 2\n")

    def test_cli_sync_and_push_use_the_saved_connection(self):
        run("server", "connect", "alice@127.0.0.1", "--server", self.repo, "--base", "resources", code=0)
        got = run("server", "sync", "--server", self.repo, "--test", str(self.remote), "--since", "live", code=1)
        self.assertEqual(got["connection"], "127.0.0.1")
        self.assertEqual(got["conflicts"], ["resources/[local]/shop/server.lua"])
        plan = run("server", "sync", "--server", self.repo, "--test", str(self.remote), "--since", "live", "--apply", code=1)
        self.assertEqual(plan["applied"], 2)
        # push now stops on the same server edit and points at host sync
        shop = self.repo / "resources" / "[local]" / "shop"
        (shop / "server.lua").write_text("return 2\n", encoding="utf-8", newline="\n")
        ref = run("server", "push", "--server", self.repo, "--test", str(self.remote), code=1)
        self.assertIn("resources/[local]/shop/server.lua", ref["foreign_changes"])
        self.assertIn("host sync", ref["next"])
        self.assertIn("--apply", ref["next"])
