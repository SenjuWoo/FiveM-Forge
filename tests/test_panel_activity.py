"""Host panel activity feed: the change index before a full `server sync --all` read."""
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

from fivemforge.server import connections
from fivemforge.server import panel
from fivemforge.server import push as spush
from fivemforge.server import sync as ssync
from fivemforge.util import ForgeError


class PanelFeed(Temp):
    def test_parse_panel_url_from_server_page_and_base(self):
        self.assertEqual(panel.parse_panel("https://control.example/server/1a2b3c4d/activity"),
                         {"url": "https://control.example", "server": "1a2b3c4d"})
        self.assertEqual(panel.parse_panel("https://control.example/", "abc12345"),
                         {"url": "https://control.example", "server": "abc12345"})
        self.assertEqual(panel.parse_panel("https://control.example/panel"), {"url": "https://control.example/panel", "server": ""})
        bad = run("server", "connect", "alice@host", "--server", self.dir, "--base", "/resources",
                  "--panel", "control.example", code=2)
        self.assertIn("URL", bad["error"])

    def test_extract_paths_from_pterodactyl_and_wings_events(self):
        entries = [
            {"event": "server:sftp.write", "properties": {"files": ["/txData/X/resources/[own]/a/client.lua"]}},
            {"event": "server:sftp.create", "properties": {"files": ["/txData/X/resources/[own]/b"]}},
            {"event": "server:sftp.delete", "properties": {"files": ["/txData/X/resources/[own]/old.lua"]}},
            {"event": "server:sftp.rename", "properties": {"files": [{"from": "/txData/X/resources/a.lua", "to": "/txData/X/resources/b.lua"}]}},
            {"event": "server:file.write", "properties": {"file": "/resources/[own]/a/config.lua"}},
            {"event": "server:file.uploaded", "properties": {"directory": "/resources/upload/", "file": "new.lua"}},
            {"event": "server:file.delete", "properties": {"directory": "/resources/[own]/a/", "files": ["one.lua", "two.lua"]}},
            {"event": "server:file.rename", "properties": {"directory": "/resources/", "files": [{"from": "x.lua", "to": "y.lua"}]}},
            {"event": "server:file.create-directory", "properties": {"directory": "/resources/", "name": "newres"}},
            {"event": "server:file.read", "properties": {"file": "/resources/ignored.lua"}},
            {"event": "server:power.start", "properties": {}},
        ]
        got = panel.extract_paths(entries)
        self.assertEqual(got, [
            "/resources/[own]/a/config.lua",
            "/resources/[own]/a/one.lua",
            "/resources/[own]/a/two.lua",
            "/resources/newres",
            "/resources/upload/new.lua",
            "/resources/x.lua",
            "/resources/y.lua",
            "/txData/X/resources/[own]/a/client.lua",
            "/txData/X/resources/[own]/b",
            "/txData/X/resources/[own]/old.lua",
            "/txData/X/resources/a.lua",
            "/txData/X/resources/b.lua",
        ])

    def test_settings_resolves_key_from_saved_name_or_environment(self):
        with mock.patch.dict(os.environ, {"FIVEMFORGE_PANEL_KEY": "envkey"}, clear=False):
            cfg = panel.settings({"panel": {"url": "https://control.example", "server": "1a2b3c4d"}})
            self.assertEqual((cfg["url"], cfg["server"], cfg["key"], cfg["key_source"]),
                             ("https://control.example", "1a2b3c4d", "envkey", "environment FIVEMFORGE_PANEL_KEY"))
            self.assertEqual(cfg["full_hours"], 24.0)
        with mock.patch.dict(os.environ, {"PANEL_TEST_KEY": "other"}, clear=False):
            cfg = panel.settings({"panel_key": "saved", "panel": "https://control.example/server/1a2b3c4d/activity",
                                  "panel_key_env": "PANEL_TEST_KEY", "panel_full_hours": 12})
            self.assertEqual((cfg["url"], cfg["server"], cfg["key"], cfg["full_hours"]),
                             ("https://control.example", "1a2b3c4d", "saved", 12.0))
        with mock.patch.dict(os.environ, {"CUSTOM_PANEL_KEY": "custom"}, clear=False):
            cfg = panel.settings({"panel": "https://control.example", "panel_server": "1a2b3c4d", "panel_key_env": "CUSTOM_PANEL_KEY"})
            self.assertEqual((cfg["key"], cfg["key_source"]), ("custom", "environment CUSTOM_PANEL_KEY"))
        self.assertIsNone(panel.settings({}))

    def test_fetch_activity_pages_and_stops_at_cursor(self):
        cursor = {"timestamp": "2026-12-28T15:00:00+00:00", "ids": ["old"]}
        calls = []

        def page(url, key, timeout=15):
            calls.append(url)
            self.assertTrue(key == "k")
            if "page=1" in url:
                return {"data": [
                    self._log("n3", "2026-12-28T15:30:00+00:00"),
                    self._log("n2", "2026-12-28T15:20:00+00:00"),
                    self._log("old", "2026-12-28T15:00:00+00:00"),
                    self._log("older", "2026-12-28T14:00:00+00:00"),
                ], "data_meta": {"pagination": {"total_pages": 3}}}
            return {"data": []}

        with mock.patch.object(panel, "_get_json", side_effect=page):
            out = panel.fetch_activity({"url": "https://control.example", "server": "1a2b3c4d", "key": "k"}, cursor=cursor)
        self.assertTrue(out["ok"])
        self.assertEqual([e["id"] for e in out["newer"]], ["n3", "n2"])
        self.assertTrue(out["boundary"])
        self.assertFalse(out["gap"])
        self.assertEqual(out["pages"], 1)
        self.assertIn("per_page=100", calls[0])
        self.assertNotIn("sort=", calls[0])

    def test_fetch_activity_reads_next_pages_ignoring_sort_and_detects_pruned_logs(self):
        def two_pages(url, key, timeout=15):
            if "?page=1&" in url:
                return {"data": [self._log("b", "2026-12-28T15:10:00+00:00"), self._log("a", "2026-12-28T15:05:00+00:00")],
                        "meta": {"pagination": {"current_page": 1, "total_pages": 2}}}
            return {"data": [self._log("c", "2026-12-28T15:20:00+00:00"), self._log("old", "2026-12-28T15:00:00+00:00")],
                    "meta": {"pagination": {"current_page": 2, "total_pages": 2}}}

        cursor = {"timestamp": "2026-12-28T15:00:00+00:00", "ids": ["old"]}
        with mock.patch.object(panel, "_get_json", side_effect=two_pages):
            out = panel.fetch_activity({"url": "https://control.example", "server": "1a2b3c4d", "key": "k"}, cursor=cursor)
        self.assertTrue(out["ok"])
        self.assertEqual(out["pages"], 2)
        self.assertEqual([e["id"] for e in out["newer"]], ["c", "b", "a"])
        self.assertTrue(out["boundary"])
        self.assertFalse(out["gap"])

        def pruned(url, key, timeout=15):
            return {"data": [self._log("new", "2026-12-28T16:00:00+00:00")],
                    "meta": {"pagination": {"current_page": 1, "total_pages": 1}}}

        with mock.patch.object(panel, "_get_json", side_effect=pruned):
            out = panel.fetch_activity({"url": "https://control.example", "server": "1a2b3c4d", "key": "k"}, cursor=cursor)
        self.assertTrue(out["ok"])
        self.assertTrue(out["gap"])

    def test_fetch_activity_reports_missing_permission_without_raising(self):
        def denied(url, key, timeout=15):
            raise panel.PanelError("panel refused activity access (HTTP 403; the Client API key needs activity read permission)")

        with mock.patch.object(panel, "_get_json", side_effect=denied):
            out = panel.fetch_activity({"url": "https://control.example", "server": "1a2b3c4d", "key": "k"})
        self.assertFalse(out["ok"])
        self.assertIn("HTTP 403", out["reason"])
        no_key = panel.fetch_activity({"url": "https://control.example", "server": "1a2b3c4d", "key": ""})
        self.assertFalse(no_key["ok"])
        self.assertIn("key", no_key["reason"])

    def test_match_paths_handles_server_prefixes_and_directory_events(self):
        candidates = {
            "resources/shop/server.lua": ["shop/server.lua", "resources/shop/server.lua"],
            "resources/shop/client/main.lua": ["shop/client/main.lua", "resources/shop/client/main.lua"],
            "resources/other/server.lua": ["other/server.lua", "resources/other/server.lua"],
        }
        self.assertEqual(panel.match_paths(["/txData/X/resources/shop/server.lua"], candidates), ["resources/shop/server.lua"])
        self.assertEqual(panel.match_paths(["/resources/shop"], candidates),
                         ["resources/shop/server.lua", "resources/shop/client/main.lua"])
        self.assertEqual(panel.match_paths(["/resources/"], candidates), list(candidates))
        self.assertEqual(panel.match_paths(["/elsewhere/server.lua"], candidates), [])

    def test_empty_activity_and_nested_settings_and_cursor_merge(self):
        cursor = {"timestamp": "2026-12-28T15:00:00+00:00", "ids": ["old"]}
        with mock.patch.object(panel, "_get_json", return_value={"data": [], "meta": {"pagination": {"total_pages": 0}}}):
            out = panel.fetch_activity({"url": "https://control.example", "server": "1a2b3c4d", "key": "k"}, cursor=cursor)
        self.assertTrue(out["ok"])
        self.assertEqual(out["newer"], [])
        self.assertFalse(out["boundary"])
        self.assertFalse(out["gap"])
        cfg = panel.settings({"panel": {"url": "https://control.example", "server": "1a2b3c4d", "key_env": "FIVEMFORGE_PANEL_KEY"}})
        self.assertEqual((cfg["url"], cfg["server"], cfg["full_hours"]), ("https://control.example", "1a2b3c4d", 24.0))
        raw = self._log("a", "2026-12-28T15:00:00+00:00")
        self.assertEqual(panel.newest_cursor([raw]), {"timestamp": "2026-12-28T15:00:00+00:00", "ids": ["a"],
                                                     "full_at": "", "updated_at": ""})
        self.assertEqual(panel.parse_panel("https://example.net/panel/server/abc123/activity"),
                         {"url": "https://example.net/panel", "server": "abc123"})

    def test_fetch_activity_walks_oldest_first_pages_from_the_last_page(self):
        calls = []

        def page_json(url, key, timeout=15):
            calls.append(url)
            number = int(url.split("&page=")[1].split("&")[0]) if "&page=" in url else int(url.split("?page=")[1].split("&")[0])
            pages = {
                1: [self._log("old", "2026-12-28T15:00:00+00:00"), self._log("a", "2026-12-28T15:05:00+00:00")],
                2: [self._log("b", "2026-12-28T15:10:00+00:00"), self._log("mid", "2026-12-28T15:15:00+00:00")],
                3: [self._log("c", "2026-12-28T15:20:00+00:00"), self._log("d", "2026-12-28T15:25:00+00:00")],
            }
            return {"data": pages[number], "meta": {"pagination": {"total_pages": 3}}}

        cursor = {"timestamp": "2026-12-28T15:00:00+00:00", "ids": ["old"]}
        with mock.patch.object(panel, "_get_json", side_effect=page_json):
            out = panel.fetch_activity({"url": "https://control.example", "server": "1a2b3c4d", "key": "k"}, cursor=cursor)
        self.assertTrue(out["ok"])
        self.assertEqual(out["pages"], 3)
        self.assertEqual([e["id"] for e in out["newer"]], ["d", "c", "mid", "b", "a"])
        self.assertTrue(out["boundary"])
        self.assertFalse(out["gap"])
        self.assertEqual(calls[0].split("?")[1].split("&")[0], "page=1")
        self.assertEqual([c.split("page=")[1].split("&")[0] for c in calls], ["1", "3", "2"])

        calls.clear()
        with mock.patch.object(panel, "_get_json", side_effect=page_json):
            newest = panel.fetch_activity({"url": "https://control.example", "server": "1a2b3c4d", "key": "k"}, full=True)
        self.assertEqual(newest["newest"], {"timestamp": "2026-12-28T15:25:00+00:00", "ids": ["d"]})
        self.assertEqual(newest["pages"], 2)

    def test_download_file_follows_signed_url_without_the_key(self):
        seen = []

        def fake_get(url, key, timeout=15):
            seen.append((url, key))
            return {"attributes": {"url": "https://signed.example/file?sig=1"}}

        class Reply:
            headers = {}

            def read(self):
                return b"o = 2\n"

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

        with mock.patch.object(panel, "_get_json", side_effect=fake_get), \
                mock.patch.object(panel.urllib.request, "urlopen", return_value=Reply()) as opened:
            got = panel.download_file({"url": "https://control.example", "server": "1a2b3c4d", "key": "secret"}, "resources/shop/other.lua")
        self.assertEqual(got, b"o = 2\n")
        self.assertEqual(seen, [("https://control.example/api/client/servers/1a2b3c4d/files/download?file=/resources/shop/other.lua", "secret")])
        request = opened.call_args.args[0]
        self.assertEqual(request.full_url, "https://signed.example/file?sig=1")
        self.assertNotIn("Authorization", request.headers)

        with mock.patch.object(panel, "_get_json", side_effect=panel.PanelError("panel or server id not found (HTTP 404)")):
            self.assertIsNone(panel.download_file({"url": "https://control.example", "server": "1a2b3c4d", "key": "k"}, "/x.lua"))
        with mock.patch.object(panel, "_get_json", side_effect=panel.PanelError("panel refused activity access (HTTP 403)")):
            with self.assertRaises(panel.PanelError):
                panel.download_file({"url": "https://control.example", "server": "1a2b3c4d", "key": "k"}, "/x.lua")

    def test_check_and_setup_give_exact_steps_on_missing_or_bad_key(self):
        cfg = {"url": "https://control.example", "server": "1a2b3c4d", "key": ""}
        got = panel.check(cfg)
        self.assertFalse(got["ok"])
        joined = " ".join(got["setup"])
        for wanted in ("https://control.example/server/1a2b3c4d/activity", "Account -> API Credentials", "ptlc_",
                       "FIVEMFORGE_PANEL_KEY", ".fivemforge/connections.json", "--no-activity"):
            self.assertIn(wanted, joined)
        with mock.patch.object(panel, "_get_json", return_value={"data": [{"id": "x"}]}) as probe:
            ok = panel.check({"url": "https://control.example", "server": "1a2b3c4d", "key": "k"})
        self.assertEqual((ok["ok"], ok["status"], probe.call_args.args[0]),
                         (True, 200, "https://control.example/api/client/servers/1a2b3c4d/activity?page=1&per_page=1"))
        with mock.patch.object(panel, "_get_json", side_effect=panel.PanelError("panel rejected the API key (HTTP 401)")):
            bad = panel.check({"url": "https://control.example", "server": "1a2b3c4d", "key": "bad"})
        self.assertFalse(bad["ok"])
        self.assertIn("HTTP 401", bad["reason"])
        self.assertTrue(bad["setup"])

    def _log(self, id_: str, timestamp: str, event: str = "server:sftp.write", files=None) -> dict:
        return {"id": id_, "attributes": {"id": id_, "event": event, "properties": {"files": files or ["/x"]}, "timestamp": timestamp}}


class PanelConnect(Temp):
    def setUp(self):
        super().setUp()
        self.ssh = self.dir / "ssh_config"
        self.ssh.write_text("", encoding="utf-8")
        patcher = mock.patch.dict(os.environ, {"FIVEMFORGE_SSH_CONFIG": str(self.ssh), "FIVEM_FORGE_OFFLINE": "1"})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.repo = self.dir / "repo"
        self.repo.mkdir()

    def test_connect_saves_panel_fields_and_never_prints_the_key(self):
        r = run("server", "connect", "alice@gamebox.example", "--server", self.repo, "--base", "/resources",
                "--panel", "https://control.example.com/server/1a2b3c4d/activity",
                "--panel-key", "ptlc_SUPERSECRET", "--panel-full-hours", "12", code=0)
        self.assertEqual((r["panel"], r["panel_server"], r["panel_key_saved"], r["panel_full_hours"]),
                         ("https://control.example.com", "1a2b3c4d", True, 12.0))
        self.assertNotIn("ptlc_SUPERSECRET", json.dumps(r))
        listing = run("server", "connections", "--server", self.repo, code=0)
        self.assertNotIn("ptlc_SUPERSECRET", json.dumps(listing))
        row = listing["connections"][0]
        self.assertEqual((row["panel"], row["panel_server"], row["panel_key_saved"]), ("https://control.example.com", "1a2b3c4d", True))
        cfg = connections.resolve(self.repo, "")
        self.assertEqual(cfg["panel"]["url"], "https://control.example.com")
        self.assertEqual(cfg["panel"]["server"], "1a2b3c4d")
        self.assertEqual(cfg["panel"]["key"], "ptlc_SUPERSECRET")
        stored = json.loads((self.repo / ".fivemforge" / "connections.json").read_text(encoding="utf-8"))
        self.assertEqual(stored["connections"]["gamebox.example"]["panel_key"], "ptlc_SUPERSECRET")
        self.assertEqual((self.repo / ".fivemforge" / ".gitignore").read_text(encoding="utf-8"), "*\n")

    def test_hidden_prompt_saves_the_key_without_echoing_it(self):
        with mock.patch.object(connections.getpass, "getpass", return_value="ptlc_HIDDEN") as prompt:
            r = run("server", "connect", "alice@gamebox.example", "--server", self.repo, "--base", "/resources",
                    "--panel", "https://control.example/server/1a2b3c4d/activity", "--panel-key-prompt", code=0)
        prompt.assert_called_once()
        self.assertNotIn("ptlc_HIDDEN", json.dumps(r))
        self.assertEqual((r["panel_key_saved"], r["panel"], r["panel_server"]), (True, "https://control.example", "1a2b3c4d"))
        self.assertEqual(panel.settings(connections.resolve(self.repo, ""))["key"], "ptlc_HIDDEN")

    def test_connections_file_is_ignored_by_git(self):
        subprocess.run(["git", "init", "-q", str(self.repo)], check=True)
        run("server", "connect", "alice@gamebox.example", "--server", self.repo, "--base", "/resources",
            "--panel", "https://control.example/server/1a2b3c4d/activity", "--panel-key", "ptlc_SECRET", code=0)
        checked = subprocess.run(["git", "-C", str(self.repo), "check-ignore", "-q", ".fivemforge/connections.json"])
        self.assertEqual(checked.returncode, 0)

    def test_shared_panel_facts_are_inherited_and_key_can_come_from_env(self):
        (self.repo / ".fivemforge.json").write_text(json.dumps({
            "sftp": {"prod": {"host": "gamebox.example", "base": "/resources", "panel": "https://control.example",
                              "panel_server": "1a2b3c4d", "panel_key_env": "FIVEMFORGE_PANEL_KEY"}}
        }) + "\n", encoding="utf-8")
        with mock.patch.dict(os.environ, {"FIVEMFORGE_PANEL_KEY": "envsecret"}, clear=False):
            r = run("server", "connect", "prod", "--user", "alice", "--server", self.repo, code=0)
            self.assertEqual((r["panel"], r["panel_server"], r["panel_key_saved"]), ("https://control.example", "1a2b3c4d", False))
            cfg = connections.resolve(self.repo, "")
            panel_cfg = panel.settings(cfg)
        self.assertEqual((panel_cfg["key"], panel_cfg["key_source"]), ("envsecret", "environment FIVEMFORGE_PANEL_KEY"))

    def test_shared_activity_page_url_supplies_the_server_id(self):
        (self.repo / ".fivemforge.json").write_text(json.dumps({
            "sftp": {"host": "gamebox.example", "base": "/resources",
                     "panel": "https://control.example/server/1a2b3c4d/activity"}
        }) + "\n", encoding="utf-8")
        r = run("server", "connect", "--user", "alice", "--server", self.repo, code=0)
        self.assertEqual((r["panel"], r["panel_server"]), ("https://control.example", "1a2b3c4d"))


@unittest.skipUnless(shutil.which("git"), "git is needed for sync")
class PanelSync(Temp):
    def setUp(self):
        super().setUp()
        try:
            spush._find_sftp()
            spush._find_sftp_server()
        except ForgeError as e:
            self.skipTest(str(e))
        self.ssh = self.dir / "ssh_config"
        self.ssh.write_text("", encoding="utf-8")
        patcher = mock.patch.dict(os.environ, {"FIVEMFORGE_SSH_CONFIG": str(self.ssh), "FIVEMFORGE_PANEL_KEY": "ptlc_env"})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.repo = self.dir / "repo"
        self.remote = Path(tempfile.mkdtemp(prefix="forge-panel-remote-"))
        self.addCleanup(shutil.rmtree, self.remote, ignore_errors=True)
        self._make_repo()

    def _make_repo(self):
        repo, remote = self.repo, self.remote / "resources" / "shop"
        repo.mkdir()
        remote.mkdir(parents=True)
        git = shutil.which("git")

        def g(*args):
            subprocess.run([git, "-C", str(repo), *args], capture_output=True, text=True, check=True)

        def w(path, text):
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8", newline="\n")

        g("init")
        g("config", "user.email", "t@example.invalid")
        g("config", "user.name", "Test")
        g("config", "core.autocrlf", "false")
        w(repo / ".fivemforge.json", json.dumps({
            "sftp": {"host": "127.0.0.1", "base": "resources", "panel": "https://control.example",
                     "panel_server": "1a2b3c4d", "panel_key_env": "FIVEMFORGE_PANEL_KEY"},
            "server_owned": [],
        }) + "\n")
        w(repo / "resources/shop/fxmanifest.lua", "fx_version 'cerulean'\ngame 'gta5'\nserver_script 'server.lua'\n")
        w(repo / "resources/shop/server.lua", "return 1\n")
        w(repo / "resources/shop/other.lua", "o = 1\n")
        w(remote / "fxmanifest.lua", "fx_version 'cerulean'\ngame 'gta5'\nserver_script 'server.lua'\n")
        w(remote / "server.lua", "return 1\n")
        w(remote / "other.lua", "o = 1\n")
        g("add", "-A")
        g("commit", "-m", "v1")
        g("tag", "live")

    def test_full_then_incremental_uses_activity_and_writes_cursor(self):
        newest = {"timestamp": "2026-12-28T15:00:00+00:00", "ids": ["e1"]}
        entry = {"id": "e2", "attributes": {"id": "e2", "event": "server:sftp.write",
                                            "properties": {"files": ["/txData/X/resources/shop/other.lua"]},
                                            "timestamp": "2026-12-28T15:10:00+00:00"}}
        calls = []

        def feed(cfg, cursor=None, full=False):
            calls.append((cursor, full))
            if full:
                return {"ok": True, "entries": [], "newer": [], "pages": 1, "newest": newest, "boundary": True, "gap": False, "reason": ""}
            return {"ok": True, "entries": [entry], "newer": [entry], "pages": 1, "newest": None, "boundary": True, "gap": False, "reason": ""}

        with mock.patch.object(panel, "fetch_activity", side_effect=feed):
            first = ssync.sync(self.repo, base="resources", since="live", all_files=True, test_dir=str(self.remote))
        self.assertEqual(first["activity"]["mode"], "full")
        self.assertEqual(first["activity"]["fetched"], 3)
        self.assertEqual(calls[-1], (None, True))
        cursor_file = self.repo / ".fivemforge" / "panel-cursor.json"
        self.assertTrue(cursor_file.is_file())
        saved = json.loads(cursor_file.read_text(encoding="utf-8"))["cursors"]
        self.assertEqual(list(saved.values())[0]["timestamp"], newest["timestamp"])

        (self.remote / "resources" / "shop" / "other.lua").write_text("o = 2\n", encoding="utf-8", newline="\n")
        with mock.patch.object(panel, "fetch_activity", side_effect=feed):
            second = ssync.sync(self.repo, base="resources", since="live", all_files=True, test_dir=str(self.remote))
        self.assertEqual(second["activity"]["mode"], "incremental")
        self.assertEqual(second["activity"]["entries"], 1)
        self.assertEqual(second["activity"]["fetched"], 1)
        self.assertEqual(second["server_changed"], ["resources/shop/other.lua"])
        self.assertEqual(calls[-1][1], False)
        self.assertEqual(calls[-1][0]["timestamp"], newest["timestamp"])
        saved2 = json.loads(cursor_file.read_text(encoding="utf-8"))["cursors"]
        self.assertEqual(list(saved2.values())[0]["timestamp"], "2026-12-28T15:10:00+00:00")

        # --no-activity reads every tracked file and leaves the activity feed alone
        def boom(*args, **kwargs):
            raise AssertionError("activity feed should not be queried")

        with mock.patch.object(panel, "fetch_activity", side_effect=boom):
            forced = ssync.sync(self.repo, base="resources", since="live", all_files=True, test_dir=str(self.remote), no_activity=True)
        self.assertEqual((forced["activity"]["mode"], forced["activity"]["fetched"]), ("full", 3))

    def test_missing_permission_or_pruned_log_falls_back_to_the_full_scan(self):
        with mock.patch.object(panel, "fetch_activity", return_value={"ok": False, "reason": "panel refused activity access (HTTP 403)"}):
            r = ssync.sync(self.repo, base="resources", since="live", all_files=True, test_dir=str(self.remote))
        self.assertTrue(r["ok"])
        self.assertEqual(r["activity"]["mode"], "full")
        self.assertIn("403", r["activity"]["fallback"])
        self.assertEqual(r["activity"]["fetched"], 3)
        self.assertTrue(r["same"])

        with mock.patch.object(panel, "fetch_activity", return_value={"ok": True, "entries": [], "newer": [], "pages": 1,
                                                                       "newest": {"timestamp": "2026-12-28T16:00:00+00:00", "ids": ["z"]},
                                                                       "boundary": False, "gap": True, "reason": ""}):
            r2 = ssync.sync(self.repo, base="resources", since="live", all_files=True, test_dir=str(self.remote))
        self.assertEqual(r2["activity"]["mode"], "full")
        self.assertIn("pruned", r2["activity"]["fallback"])
        self.assertEqual(r2["activity"]["fetched"], 3)

    def test_unrelated_events_advance_cursor_without_reading_files(self):
        def full_feed(cfg, cursor=None, full=False):
            return {"ok": True, "entries": [{"id": "e0", "timestamp": "2026-12-28T15:00:00+00:00",
                                             "event": "server:power.start", "properties": {}}],
                    "newer": [], "pages": 1, "newest": {"timestamp": "2026-12-28T15:00:00+00:00", "ids": ["e0"]},
                    "boundary": True, "gap": False, "reason": ""}

        with mock.patch.object(panel, "fetch_activity", side_effect=full_feed):
            first = ssync.sync(self.repo, base="resources", since="live", all_files=True, test_dir=str(self.remote))
        self.assertEqual(first["activity"]["mode"], "full")

        unrelated = {"id": "e3", "attributes": {"id": "e3", "event": "server:power.start",
                                                "properties": {}, "timestamp": "2026-12-28T16:00:00+00:00"}}

        def incremental(cfg, cursor=None, full=False):
            return {"ok": True, "entries": [unrelated], "newer": [unrelated], "pages": 1,
                    "newest": None, "boundary": True, "gap": False, "reason": ""}

        with mock.patch.object(panel, "fetch_activity", side_effect=incremental):
            second = ssync.sync(self.repo, base="resources", since="live", all_files=True, test_dir=str(self.remote))
        self.assertTrue(second["ok"])
        self.assertEqual(second["counts"], {})
        self.assertEqual((second["activity"]["used"], second["activity"]["mode"], second["activity"]["entries"],
                          second["activity"]["paths"], second["activity"]["fetched"]), (True, "incremental", 1, 0, 0))
        self.assertIn("no changed tracked", second["note"])
        saved = json.loads((self.repo / ".fivemforge" / "panel-cursor.json").read_text(encoding="utf-8"))["cursors"]
        self.assertEqual(list(saved.values())[0]["timestamp"], "2026-12-28T16:00:00+00:00")

    def test_periodic_full_check_and_missing_key_fallback(self):
        with mock.patch.object(panel, "fetch_activity", return_value={
                "ok": True, "entries": [], "newer": [], "pages": 1,
                "newest": {"timestamp": "2026-12-28T15:00:00+00:00", "ids": ["e0"]},
                "boundary": True, "gap": False, "reason": ""}):
            ssync.sync(self.repo, base="resources", since="live", all_files=True, test_dir=str(self.remote))
        cursor_file = self.repo / ".fivemforge" / "panel-cursor.json"
        data = json.loads(cursor_file.read_text(encoding="utf-8"))
        for state in data["cursors"].values():
            state["full_at"] = "2020-01-01T00:00:00+00:00"
        cursor_file.write_text(json.dumps(data), encoding="utf-8")
        calls = []

        def feed(cfg, cursor=None, full=False):
            calls.append(full)
            return {"ok": True, "entries": [], "newer": [], "pages": 1,
                    "newest": {"timestamp": "2026-12-28T17:00:00+00:00", "ids": ["e9"]},
                    "boundary": True, "gap": False, "reason": ""}

        with mock.patch.object(panel, "fetch_activity", side_effect=feed):
            periodic = ssync.sync(self.repo, base="resources", since="live", all_files=True, test_dir=str(self.remote))
        self.assertEqual(calls[-1], True)
        self.assertEqual((periodic["activity"]["mode"], periodic["activity"]["reason"], periodic["activity"]["fetched"]),
                         ("full", "periodic full check", 3))

        with mock.patch.dict(os.environ, {"FIVEMFORGE_PANEL_KEY": ""}, clear=False):
            missing = ssync.sync(self.repo, base="resources", since="live", all_files=True, test_dir=str(self.remote))
        self.assertEqual((missing["activity"]["mode"], missing["activity"]["fetched"]), ("full", 3))
        self.assertIn("key", missing["activity"]["fallback"])

    def test_incremental_includes_local_changes_with_activity_paths(self):
        with mock.patch.object(panel, "fetch_activity", return_value={
                "ok": True, "entries": [], "newer": [], "pages": 1,
                "newest": {"timestamp": "2026-12-28T15:00:00+00:00", "ids": ["e1"]},
                "boundary": True, "gap": False, "reason": ""}):
            ssync.sync(self.repo, base="resources", since="live", all_files=True, test_dir=str(self.remote))
        (self.repo / "resources" / "shop" / "server.lua").write_text("return 2\n", encoding="utf-8", newline="\n")
        (self.remote / "resources" / "shop" / "other.lua").write_text("o = 2\n", encoding="utf-8", newline="\n")
        entry = {"id": "e2", "attributes": {"id": "e2", "event": "server:file.write",
                                            "properties": {"file": "/resources/shop/other.lua"},
                                            "timestamp": "2026-12-28T15:10:00+00:00"}}
        with mock.patch.object(panel, "fetch_activity", return_value={
                "ok": True, "entries": [entry], "newer": [entry], "pages": 1, "newest": None,
                "boundary": True, "gap": False, "reason": ""}):
            got = ssync.sync(self.repo, base="resources", since="live", all_files=True, test_dir=str(self.remote))
        self.assertEqual(got["local_changed"], ["resources/shop/server.lua"])
        self.assertEqual(got["server_changed"], ["resources/shop/other.lua"])
        self.assertEqual(got["activity"]["fetched"], 2)

    def test_incremental_downloads_through_the_panel_without_sftp(self):
        with mock.patch.object(panel, "fetch_activity", return_value={
                "ok": True, "entries": [], "newer": [], "pages": 1,
                "newest": {"timestamp": "2026-12-28T15:00:00+00:00", "ids": ["e1"]},
                "boundary": True, "gap": False, "reason": ""}):
            ssync.sync(self.repo, base="resources", since="live", all_files=True, test_dir=str(self.remote))
        entry = {"id": "e2", "attributes": {"id": "e2", "event": "server:file.write",
                                            "properties": {"file": "/txData/X/resources/shop/other.lua"},
                                            "timestamp": "2026-12-28T15:10:00+00:00"}}
        downloaded = []

        def download(cfg, path, timeout=20):
            downloaded.append(path)
            return b"o = 2\n"

        with mock.patch.object(panel, "fetch_activity", return_value={
                "ok": True, "entries": [entry], "newer": [entry], "pages": 1, "newest": None,
                "boundary": True, "gap": False, "reason": ""}), \
                mock.patch.object(panel, "download_file", side_effect=download), \
                mock.patch.object(spush, "Session", side_effect=AssertionError("SFTP should not be opened")):
            got = ssync.sync(self.repo, base="resources", since="live", all_files=True)
        self.assertEqual(got["server_changed"], ["resources/shop/other.lua"])
        self.assertEqual(got["activity"]["source"], "panel")
        self.assertEqual(got["activity"]["fetched"], 1)
        self.assertEqual(downloaded, ["/txData/X/resources/shop/other.lua"])
        self.assertNotIn("file_fallback", got["activity"])
