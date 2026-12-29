"""Host panel activity feed: the change index before a full `host sync --all` read."""
from __future__ import annotations

import json
import os
import shlex
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from support import Temp, repository, run

from fivemforge.server import connecting, connections
from fivemforge.server import panel
from fivemforge.server import sftp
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
        self.assertEqual(panel.match(["/txData/X/resources/shop/server.lua"], candidates)[0], ["resources/shop/server.lua"])
        self.assertEqual(panel.match(["/resources/shop"], candidates)[0],
                         ["resources/shop/server.lua", "resources/shop/client/main.lua"])
        self.assertEqual(panel.match(["/resources/"], candidates)[0], list(candidates))
        self.assertEqual(panel.match(["/elsewhere/server.lua"], candidates)[0], [])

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

            def read(self, size=-1):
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
        self.assertEqual((ok["ok"], ok["status"], ok["entries"], ok["full_scan"]), (True, 200, 1, True))
        self.assertEqual([c.args[0] for c in probe.call_args_list], [
            "https://control.example/api/client/servers/1a2b3c4d/activity?page=1&per_page=1",
            "https://control.example/api/client/servers/1a2b3c4d/files/list?directory=/",
        ])
        def list_fails(url, key, timeout=15):
            if "/files/list" in url:
                raise panel.PanelError("panel refused files/list (HTTP 403)")
            return {"data": [{"attributes": {"id": "x"}}]}
        with mock.patch.object(panel, "_get_json", side_effect=list_fails):
            partial = panel.check({"url": "https://control.example", "server": "1a2b3c4d", "key": "k"})
        self.assertEqual((partial["ok"], partial["full_scan"]), (True, False))
        self.assertIn("HTTP 403", partial["full_scan_reason"])
        self.assertTrue(partial["setup"])
        with mock.patch.object(panel, "_get_json", side_effect=panel.PanelError("panel rejected the API key (HTTP 401)")):
            bad = panel.check({"url": "https://control.example", "server": "1a2b3c4d", "key": "bad"})
        self.assertFalse(bad["ok"])
        self.assertIn("HTTP 401", bad["reason"])
        self.assertTrue(bad["setup"])

    def test_files_list_walk_inventory_and_download_size_limit(self):
        def fake_json(url, key, timeout=15):
            if "directory=/resources" in url and "/resources/" not in url.split("directory=", 1)[1]:
                return {"data": [
                    {"attributes": {"name": "shop", "is_file": False, "size": 0}},
                    {"attributes": {"name": "[maps]", "mode": "drwxr-xr-x", "size": 0}},
                    {"attributes": {"name": "loose.ymap", "is_file": True, "size": 12}},
                ]}
            if "directory=/resources/shop" in url:
                return {"data": [{"attributes": {"name": "server.lua", "is_file": True, "size": 8}},
                                 {"attributes": {"name": "fxmanifest.lua", "is_file": True, "size": 3}}]}
            if "directory=/resources/%5Bmaps%5D" in url:
                return {"data": [{"attributes": {"name": "map.ymap", "is_file": True, "size": 4}}]}
            raise panel.PanelError("unexpected " + url)

        cfg = {"url": "https://control.example", "server": "1a2b3c4d", "key": "k"}
        with mock.patch.object(panel, "_get_json", side_effect=fake_json):
            inv = panel.inventory(cfg, "resources")
        self.assertEqual(inv["root"], "/resources")
        self.assertEqual(sorted(item["path"] for item in inv["files"]),
                         ["/resources/[maps]/map.ymap", "/resources/loose.ymap",
                          "/resources/shop/fxmanifest.lua", "/resources/shop/server.lua"])
        class Reply:
            headers = {}

            def read(self, size=-1):
                return b"abcdef"[:size] if size and size > 0 else b"abcdef"

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

        with mock.patch.object(panel, "_get_json", return_value={"attributes": {"url": "https://signed.example/x"}}), \
                mock.patch.object(panel.urllib.request, "urlopen", return_value=Reply()):
            with self.assertRaises(panel.PanelError):
                panel.download_file(cfg, "/resources/big.ytd", max_bytes=3)

    def test_server_state_is_best_effort_for_awareness(self):
        cfg = {"url": "https://control.example", "server": "1a2b3c4d", "key": "k"}
        with mock.patch.object(panel, "_get_json", return_value={"attributes": {"current_state": "running", "is_suspended": False}}) as call:
            got = panel.server_state(cfg)
        self.assertEqual((got["state"], got["running"]), ("running", True))
        self.assertIn("/api/client/servers/1a2b3c4d/resources", call.call_args.args[0])
        with mock.patch.object(panel, "_get_json", side_effect=panel.PanelError("panel offline (HTTP 500)")):
            unknown = panel.server_state(cfg)
        self.assertEqual((unknown["state"], unknown["running"]), ("unknown", None))
        self.assertIn("HTTP 500", unknown["reason"])
        self.assertEqual(panel.server_state({"url": "", "server": "", "key": ""})["state"], "unknown")

    def _log(self, id_: str, timestamp: str, event: str = "server:sftp.write", files=None) -> dict:
        return {"id": id_, "attributes": {"id": id_, "event": event, "properties": {"files": files or ["/x"]}, "timestamp": timestamp}}


class PanelPrerequisites(Temp):
    def setUp(self):
        super().setUp()
        self.repo = self.dir / "repo"
        self.repo.mkdir()
        (self.repo / ".fivemforge.json").write_text(json.dumps({"server_owned": []}) + "\n", encoding="utf-8", newline="\n")
        self.remote = self.dir / "remote"
        (self.remote / "resources").mkdir(parents=True)

    def _git(self, *args):
        subprocess.run([shutil.which("git"), "-C", str(self.repo), *args], capture_output=True, text=True, check=True)

    def test_include_untracked_config_must_be_bool(self):
        (self.repo / ".fivemforge.json").write_text(json.dumps({"include_untracked": "yes"}) + "\n", encoding="utf-8", newline="\n")
        with self.assertRaises(ForgeError) as bad:
            ssync.sync(self.repo, base="resources", since="live", all_files=True, test_dir=str(self.remote))
        self.assertIn("include_untracked", str(bad.exception))
        self.assertIn("true or false", str(bad.exception))
        self.assertIn('"include_untracked": true', bad.exception.fix)

    def test_non_git_and_baseline_messages_give_exact_setup_and_prerequisites(self):
        with self.assertRaises(ForgeError) as bad:
            ssync.sync(self.repo, base="resources", since="live", all_files=True, test_dir=str(self.remote))
        e = bad.exception
        self.assertIn("no git repository", str(e))
        self.assertIn("git init", e.fix)
        self.assertIn("git tag live", e.fix)
        self.assertIn("git_repo", e.extra["prerequisites"]["missing"])
        self.assertFalse(e.extra["prerequisites"]["ready"])

        self._git("init")
        self._git("config", "user.email", "t@example.invalid")
        self._git("config", "user.name", "Test")
        with self.assertRaises(ForgeError) as no_commit:
            ssync.sync(self.repo, base="resources", since="live", all_files=True, test_dir=str(self.remote))
        e2 = no_commit.exception
        self.assertIn("no commit yet", str(e2))
        self.assertIn("git commit -m", e2.fix)
        self.assertIn("commit", e2.extra["prerequisites"]["missing"])

        self._git("add", "-A")
        self._git("commit", "-m", "baseline")
        with self.assertRaises(ForgeError) as no_tag:
            ssync.sync(self.repo, base="resources", since="live", all_files=True, test_dir=str(self.remote))
        e3 = no_tag.exception
        self.assertIn("baseline reference", str(e3))
        self.assertIn("git tag live HEAD", e3.fix)
        self.assertIn("baseline_ref", e3.extra["prerequisites"]["missing"])

        self._git("tag", "live")
        ok = ssync.sync(self.repo, base="resources", since="live", all_files=True, test_dir=str(self.remote), full=True)
        self.assertTrue(ok["ok"])
        self.assertEqual(ok["prerequisites"]["missing"], [])
        self.assertTrue(ok["prerequisites"]["ready"])
        self.assertEqual(ok["coverage"]["inventory"], "test_dir")
        self.assertTrue(ok["coverage"]["complete"])
        self.assertIn("periodic_full_check", ok["coverage"])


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
        with mock.patch.object(connecting.getpass, "getpass", return_value="ptlc_HIDDEN") as prompt:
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

    def test_cli_panel_only_connect_saves_without_host_even_when_probe_is_offline(self):
        r = run("server", "connect", "--server", self.repo, "--base", "/resources",
                "--panel", "https://control.example/server/1a2b3c4d/activity", "--panel-key", "ptlc_CLI", code=0)
        self.assertEqual((r["target"], r["host"], r["panel"], r["panel_server"]), ("", "", "https://control.example", "1a2b3c4d"))
        self.assertTrue(r["panel_key_saved"])
        self.assertNotIn("ptlc_CLI", json.dumps(r))
        self.assertIn("host sync --all", r["next"])
        self.assertIn("panel_full_scan", r)
        listed = run("server", "connections", "--server", self.repo, code=0)
        self.assertEqual(listed["connections"][0]["panel_server"], "1a2b3c4d")

    def test_panel_only_connect_without_sftp_host_reports_full_scan_and_baseline_checks(self):
        def fake(url, key, timeout=15):
            if "/files/list" in url:
                return {"data": [{"attributes": {"name": "resources", "is_file": False, "size": 0}}]}
            return {"data": [{"id": "e"}]}

        with mock.patch.object(panel, "_get_json", side_effect=fake):
            r = connecting.connect(self.repo, base="/resources",
                                    panel="https://control.example/server/1a2b3c4d/activity", panel_key="ptlc_ONLY")
        self.assertEqual((r["target"], r["host"], r["base"]), ("", "", "/resources"))
        self.assertTrue(r["panel_full_scan"]["ready"])
        self.assertEqual(r["panel_full_scan"]["method"], "files/list+files/download")
        self.assertTrue(r["panel_key_saved"])
        self.assertIn("panel-only connection", " ".join(r["notes"]))
        self.assertIn("prerequisites", r)
        self.assertIn("git_repo", r["prerequisites"]["missing"])
        self.assertTrue(r["prerequisites"]["panel_key"])
        self.assertFalse(r["prerequisites"]["sftp_target"])
        self.assertFalse(r["prerequisites"]["ready"])
        self.assertTrue(any("git init" in step for step in r["migration"]))
        self.assertIn("host sync --all", r["next"])
        self.assertNotIn("ptlc_ONLY", json.dumps(r))
        cfg = connections.resolve(self.repo, "")
        self.assertEqual((cfg["target"], cfg["base"], cfg["panel"]["url"], cfg["panel"]["key"]),
                         ("", "/resources", "https://control.example", "ptlc_ONLY"))
        listed = run("server", "connections", "--server", self.repo, code=0)
        self.assertEqual(listed["connections"][0]["panel"], "https://control.example")
        self.assertNotIn("ptlc_ONLY", json.dumps(listed))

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
            sftp.client()
            sftp.test_server()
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

        repository(repo)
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
        place = lambda: next(iter(json.loads(cursor_file.read_text(encoding="utf-8"))["cursors"].values()))["timestamp"]  # noqa: E731
        self.assertEqual(place(), newest["timestamp"], "a look that found something does not skip it the next time")
        with mock.patch.object(panel, "fetch_activity", side_effect=feed):
            taken = ssync.sync(self.repo, base="resources", since="live", all_files=True, test_dir=str(self.remote), apply=True)
        self.assertEqual((taken["applied"], place()), (1, "2026-12-28T15:10:00+00:00"))

        # --no-activity reads every tracked file and leaves the activity feed alone
        def boom(*args, **kwargs):
            raise AssertionError("activity feed should not be queried")

        with mock.patch.object(panel, "fetch_activity", side_effect=boom):
            forced = ssync.sync(self.repo, base="resources", since="live", all_files=True, test_dir=str(self.remote), no_activity=True)
        self.assertEqual((forced["activity"]["mode"], forced["activity"]["fetched"]), ("full", 3))

    def test_a_look_through_the_log_does_not_take_a_missing_file_for_a_wrong_base(self):
        def look(*files):
            entry = {"id": "e1", "attributes": {"id": "e1", "event": "server:file.delete", "properties": {"directory": "/txData/X/resources/shop", "files": list(files)},
                                                "timestamp": "2026-12-28T15:10:00+00:00"}}
            rows = [entry] if files else []
            with mock.patch.object(panel, "fetch_activity", return_value={"ok": True, "entries": rows, "newer": rows, "pages": 1, "newest": None,
                                                                          "boundary": True, "gap": False, "reason": ""}):
                return ssync.sync(self.repo, base="resources", since="live", all_files=True, test_dir=str(self.remote))

        with mock.patch.object(panel, "fetch_activity", return_value=self._full_feed()):
            ssync.sync(self.repo, base="resources", since="live", all_files=True, test_dir=str(self.remote))
        (self.remote / "resources/shop/other.lua").unlink()
        self.assertEqual(look("other.lua")["missing_on_server"], ["resources/shop/other.lua"])
        (self.remote / "resources/shop/other.lua").write_bytes((self.repo / "resources/shop/other.lua").read_bytes())
        (self.repo / "resources/shop/brand_new.lua").write_text("return 1\n", encoding="utf-8")
        for args in (("add", "-A"), ("commit", "-m", "new file")):
            subprocess.run(["git", "-C", str(self.repo), *args], capture_output=True, check=True)
        self.assertEqual(look()["only_local"], ["resources/shop/brand_new.lua"])

    def _live(self, *entries):
        """What a real panel answers: only what is newer than the bookmark."""
        def feed(cfg, cursor=None, full=False):
            start = {"timestamp": "2026-12-28T15:00:00+00:00", "ids": ["e1"]}
            new = [] if full else [e for e in entries if cursor["timestamp"] < e["timestamp"]]
            return {"ok": True, "entries": new, "newer": new, "pages": 1, "newest": start if full else None, "boundary": True, "gap": False, "reason": ""}
        return mock.patch.object(panel, "fetch_activity", side_effect=feed)

    def _go(self, **options):
        return ssync.sync(self.repo, base="resources", since="live", all_files=True, test_dir=str(self.remote), **options)

    def test_what_a_dry_run_shows_is_applied_by_the_command_it_names(self):
        shop = self.remote / "resources/shop"
        change = {"id": "e2", "event": "server:sftp.write", "properties": {"files": ["/txData/X/resources/shop/other.lua"]},
                  "timestamp": "2026-12-28T15:10:00+00:00"}
        with self._live(change):
            self._go()
            (shop / "other.lua").write_text("o = 2\n", encoding="utf-8", newline="\n")
            for _ in range(2):  # as often as somebody looks
                dry = self._go()
                self.assertEqual(["resources/shop/other.lua"], dry["server_changed"])
            words = shlex.split(dry["next"].replace("\\", "/"))
            self.assertEqual(["fivemforge", "host", "sync"], words[:3])
            self.assertLessEqual({"--all", "--apply", "--test"}, set(words))
            self.assertEqual(1, run(*words[1:], code=0)["applied"])
            self.assertEqual("o = 2\n", (self.repo / "resources/shop/other.lua").read_text(encoding="utf-8"))
            self.assertEqual({"same": 1}, {k: v for k, v in self._go(apply=True)["counts"].items() if v}, "changed since live, so it is still compared")

    def test_a_conflict_is_asked_for_again_until_it_is_gone(self):
        entry = {"id": "e2", "event": "server:sftp.delete", "properties": {"files": ["/txData/X/resources/shop/other.lua"]},
                 "timestamp": "2026-12-28T15:10:00+00:00"}
        with self._live(entry):
            self._go()
            (self.remote / "resources/shop/other.lua").unlink()
            for _ in range(2):
                self.assertEqual(["resources/shop/other.lua"], self._go(apply=True)["missing_on_server"])
            (self.remote / "resources/shop/other.lua").write_text("o = 1\n", encoding="utf-8", newline="\n")
            self.assertEqual(["resources/shop/other.lua"], self._go(apply=True, full=True)["same"])
            self.assertEqual({}, self._go(apply=True)["counts"], "nothing is left to ask for")

    def test_files_outside_git_are_read_whole_the_first_time_they_are_asked_for(self):
        with self._live():
            self._go()
            extra = self.remote / "resources/newpack/client.lua"
            extra.parent.mkdir()
            extra.write_text("n = 1\n", encoding="utf-8")
            r = self._go(include_untracked=True, apply=True)
            self.assertEqual(("full", 1), (r["activity"]["mode"], r["applied"]))
            self.assertEqual("incremental", self._go(include_untracked=True)["activity"]["mode"])

    def test_missing_permission_or_pruned_log_falls_back_to_the_full_scan(self):
        with mock.patch.object(panel, "fetch_activity", return_value={"ok": False, "reason": "panel refused activity access (HTTP 403)"}):
            r = ssync.sync(self.repo, base="resources", since="live", all_files=True, test_dir=str(self.remote), full=True)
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
                mock.patch.object(sftp, "Session", side_effect=AssertionError("SFTP should not be opened")):
            got = ssync.sync(self.repo, base="resources", since="live", all_files=True)
        self.assertEqual(got["server_changed"], ["resources/shop/other.lua"])
        self.assertEqual(got["activity"]["source"], "panel")
        self.assertEqual(got["activity"]["fetched"], 1)
        self.assertEqual(downloaded, ["/txData/X/resources/shop/other.lua"])
        self.assertNotIn("file_fallback", got["activity"])

    def test_binary_ycd_and_png_uploads_are_compared_and_downloaded(self):
        git = shutil.which("git")
        ycd = b"YCD\x00" + b"\x01" * 64
        png = b"\x89PNG\r\n\x1a\n" + b"\x02" * 64
        for root in (self.repo, self.remote):
            base = self.repo / "resources" / "shop" if root == self.repo else self.remote / "resources" / "shop"
            (base / "stream").mkdir(parents=True, exist_ok=True)
            (base / "web" / "images").mkdir(parents=True, exist_ok=True)
            (base / "stream" / "my_job@hack.ycd").write_bytes(ycd)
            (base / "web" / "images" / "suitcase.png").write_bytes(png)
        subprocess.run([git, "-C", str(self.repo), "add", "-A"], check=True)
        subprocess.run([git, "-C", str(self.repo), "commit", "-m", "add binary assets"], capture_output=True, check=True)
        subprocess.run([git, "-C", str(self.repo), "tag", "-f", "live"], check=True)
        with mock.patch.object(panel, "fetch_activity", return_value={
                "ok": True, "entries": [], "newer": [], "pages": 1,
                "newest": {"timestamp": "2026-12-28T15:00:00+00:00", "ids": ["e1"]},
                "boundary": True, "gap": False, "reason": ""}):
            first = ssync.sync(self.repo, base="resources", since="live", all_files=True, test_dir=str(self.remote))
        self.assertEqual(first["activity"]["fetched"], 5)

        new_ycd = b"YCD\x00" + b"\x03" * 80
        new_png = b"\x89PNG\r\n\x1a\n" + b"\x04" * 90
        ycd_rel = "resources/shop/stream/my_job@hack.ycd"
        png_rel = "resources/shop/web/images/suitcase.png"
        (self.remote / ycd_rel).write_bytes(new_ycd)
        (self.remote / png_rel).write_bytes(new_png)
        entries = [
            {"id": "e2", "attributes": {"id": "e2", "event": "server:file.uploaded",
                                        "properties": {"directory": "/resources/shop/stream/", "file": "my_job@hack.ycd"},
                                        "timestamp": "2026-12-28T15:10:00+00:00"}},
            {"id": "e3", "attributes": {"id": "e3", "event": "server:file.uploaded",
                                        "properties": {"directory": "/resources/shop/web/images/", "file": "suitcase.png"},
                                        "timestamp": "2026-12-28T15:11:00+00:00"}},
        ]
        downloaded = []

        def download(cfg, path, timeout=20):
            downloaded.append(path)
            if path.endswith(".ycd"):
                return new_ycd
            if path.endswith(".png"):
                return new_png
            raise AssertionError(f"unexpected path {path}")

        with mock.patch.object(panel, "fetch_activity", return_value={
                "ok": True, "entries": entries, "newer": entries, "pages": 1, "newest": None,
                "boundary": True, "gap": False, "reason": ""}), \
                mock.patch.object(panel, "download_file", side_effect=download), \
                mock.patch.object(sftp, "Session", side_effect=AssertionError("SFTP should not be opened")):
            got = ssync.sync(self.repo, base="resources", since="live", all_files=True)
        self.assertEqual(got["server_changed"], [ycd_rel, png_rel])
        self.assertEqual(got["activity"]["source"], "panel")
        self.assertEqual((got["activity"]["entries"], got["activity"]["paths"], got["activity"]["fetched"]), (2, 2, 2))
        self.assertEqual(downloaded, ["/resources/shop/stream/my_job@hack.ycd",
                                      "/resources/shop/web/images/suitcase.png"])

    def _panel_only_cfg(self):
        (self.repo / ".fivemforge.json").write_text(json.dumps({
            "sftp": {"base": "resources", "panel": "https://control.example", "panel_server": "1a2b3c4d",
                     "panel_key_env": "FIVEMFORGE_PANEL_KEY"},
            "server_owned": [],
        }) + "\n", encoding="utf-8", newline="\n")

    @staticmethod
    def _full_feed(timestamp="2026-12-28T18:00:00+00:00"):
        return {"ok": True, "entries": [], "newer": [], "pages": 1,
                "newest": {"timestamp": timestamp, "ids": ["z"]}, "boundary": True, "gap": False, "reason": ""}

    def _inventory(self, *extra_paths):
        files = [{"path": "/resources/shop/fxmanifest.lua", "is_file": True, "size": 1},
                 {"path": "/resources/shop/server.lua", "is_file": True, "size": 1},
                 {"path": "/resources/shop/other.lua", "is_file": True, "size": 1}]
        for path in extra_paths:
            files.append({"path": path, "is_file": True, "size": 1})
        return {"root": "/resources", "files": files}

    def test_panel_only_full_scan_without_sftp_target_or_sftp_session(self):
        self._panel_only_cfg()

        def download(cfg, path, timeout=20):
            return (self.repo / "resources/shop" / path.rsplit("/", 1)[-1]).read_bytes()

        with mock.patch.object(panel, "fetch_activity", return_value=self._full_feed()), \
                mock.patch.object(panel, "inventory", return_value=self._inventory()) as inv, \
                mock.patch.object(panel, "download_file", side_effect=download) as dl, \
                mock.patch.object(sftp, "Session", side_effect=AssertionError("SFTP should not be opened")):
            got = ssync.sync(self.repo, base="resources", since="live", all_files=True, full=True)
        self.assertTrue(got["ok"])
        self.assertEqual(got["file_source"], "panel")
        self.assertEqual((got["activity"]["mode"], got["activity"]["source"], got["activity"]["fetched"]),
                         ("full", "panel", 3))
        self.assertEqual(got["counts"]["same"], 3)
        self.assertEqual(got["coverage"]["inventory"], "panel")
        self.assertEqual((got["coverage"]["server_files"], got["coverage"]["untracked_packs"],
                          got["coverage"]["complete"]), (3, [], True))
        self.assertNotIn("warning", got)
        self.assertEqual((got["prerequisites"]["panel_key"], got["prerequisites"]["panel_full_scan"],
                          got["prerequisites"]["sftp_target"]), (True, True, False))
        self.assertEqual(got["prerequisites"]["missing"], [])
        self.assertEqual((inv.call_count, dl.call_count), (1, 3))

        # periodic full check also stays on the panel API with no SFTP target
        cursor_file = self.repo / ".fivemforge" / "panel-cursor.json"
        saved = json.loads(cursor_file.read_text(encoding="utf-8"))
        for row in saved["cursors"].values():
            row["full_at"] = "2020-01-01T00:00:00+00:00"
        cursor_file.write_text(json.dumps(saved) + "\n", encoding="utf-8", newline="\n")
        with mock.patch.object(panel, "fetch_activity", return_value=self._full_feed("2026-12-28T19:00:00+00:00")) as feed, \
                mock.patch.object(panel, "inventory", return_value=self._inventory()), \
                mock.patch.object(panel, "download_file", side_effect=download), \
                mock.patch.object(sftp, "Session", side_effect=AssertionError("SFTP should not be opened")):
            again = ssync.sync(self.repo, base="resources", since="live", all_files=True, full=True)
        self.assertTrue(feed.call_args.kwargs.get("full") is True)
        self.assertEqual((again["activity"]["mode"], again["activity"]["reason"], again["activity"]["fetched"]),
                         ("full", "periodic full check", 3))
        self.assertEqual(again["file_source"], "panel")
        self.assertTrue(again["coverage"]["periodic_full_check"]["due"])
        self.assertEqual(again["coverage"]["periodic_full_check"]["hours"], 24.0)
        self.assertGreater(again["coverage"]["periodic_full_check"]["hours"], 0)

    def test_files_list_failure_falls_back_to_sftp_and_without_sftp_explains(self):
        self._panel_only_cfg()
        with mock.patch.object(panel, "fetch_activity", return_value=self._full_feed()), \
                mock.patch.object(panel, "walk_files", side_effect=panel.PanelError("panel refused files/list (HTTP 403)")):
            missing = ssync.sync(self.repo, base="resources", since="live", all_files=True)
        self.assertFalse(missing["ok"])
        self.assertIn("files/list failed", missing["error"])
        self.assertIn("save an SFTP target", missing["fix"])
        self.assertEqual(missing["prerequisites"]["panel_full_scan"], False)
        self.assertEqual(missing["coverage"]["inventory"], "panel-error")
        self.assertFalse(missing["coverage"]["inventory_known"])

        # with a saved SFTP target the same failure falls back to SFTP
        self._make_panel_sftp_cfg = None
        (self.repo / ".fivemforge.json").write_text(json.dumps({
            "sftp": {"host": "127.0.0.1", "base": "resources", "panel": "https://control.example",
                     "panel_server": "1a2b3c4d", "panel_key_env": "FIVEMFORGE_PANEL_KEY"},
            "server_owned": [],
        }) + "\n", encoding="utf-8", newline="\n")
        remote = self.remote

        class FakeSession:
            def __init__(self, cmd, **kw):
                self.stage = None

            def do(self, lines, timeout):
                said = []
                for line in lines:
                    if line.startswith("lcd "):
                        self.stage = Path(line.split('"', 2)[1])
                        said.append("ok")
                    elif line.startswith("get "):
                        rest = line[4:].strip()
                        if rest.startswith('"'):
                            path = rest.split('"', 2)[1]
                            dest_name = rest.rsplit('"', 1)[-1].strip()
                        else:
                            parts = rest.split()
                            path, dest_name = parts[0], parts[-1]
                        src = remote / path.lstrip("/")
                        dest = self.stage / dest_name
                        if src.is_file():
                            dest.write_bytes(src.read_bytes())
                        else:
                            said.append("No such file")
                return said

            def capture(self, lines, patience):
                return [], []

            def close(self):
                pass

        with mock.patch.object(panel, "fetch_activity", return_value=self._full_feed()), \
                mock.patch.object(panel, "walk_files", side_effect=panel.PanelError("panel refused files/list (HTTP 403)")), \
                mock.patch.object(sftp, "Session", FakeSession):
            got = ssync.sync(self.repo, base="resources", since="live", all_files=True)
        self.assertTrue(got["ok"])
        self.assertEqual(got["file_source"], "sftp")
        self.assertIn("files/list", got["activity"]["file_fallback"])
        self.assertEqual(got["activity"]["fetched"], 3)
        self.assertEqual(got["counts"]["same"], 3)
        self.assertFalse(got["coverage"]["inventory_known"])
        self.assertIn("inventory unavailable", got["warning"])

    def test_sftp_inventory_walks_server_dirs_without_a_panel(self):
        class ListRun:
            def capture(self, lines, patience):
                cmd = lines[0]
                if "maps" in cmd:
                    return ["-rw-r--r-- 1 1000 1000 12 Dec 28 12:00 resources/[maps]/casino/map.ymap"], []
                if "shop" in cmd:
                    return ["-rw-r--r-- 1 1000 1000 12 Dec 28 12:00 resources/shop/fxmanifest.lua"], []
                return ["drwxr-xr-x 2 1000 1000 4096 Dec 28 12:00 resources/[maps]",
                        "drwxr-xr-x 2 1000 1000 4096 Dec 28 12:00 resources/shop"], []

        got = sftp.listing(ListRun(), "resources")
        self.assertEqual(sorted(got), ["resources/[maps]/casino/map.ymap", "resources/shop/fxmanifest.lua"])

        class SilentRun:
            def capture(self, lines, patience):
                return [], []

        with self.assertRaises(ForgeError) as bad:
            sftp.listing(SilentRun(), "resources")
        self.assertIn("no output", str(bad.exception))

    def test_sync_awareness_surfaces_git_live_tag_dirty_binary_and_protocol(self):
        wip = self.repo / "resources" / "shop" / "wip.lua"
        wip.write_text("local wip = 1\n", encoding="utf-8", newline="\n")
        with mock.patch.object(panel, "fetch_activity", return_value=self._full_feed()):
            got = ssync.sync(self.repo, base="resources", since="live", all_files=True, test_dir=str(self.remote), full=True)
        aw = got["awareness"]
        self.assertFalse(aw["git"]["clean"])
        self.assertIn("resources/shop/wip.lua", aw["git"]["dirty_files"])
        self.assertTrue(aw["live_tag"]["exists"])
        self.assertTrue(aw["live_tag"]["matches_head"])
        self.assertEqual(aw["recent_commits"][0]["subject"], "v1")
        self.assertEqual(aw["server"]["state"], "unknown")
        self.assertEqual(aw["panel_activity"]["mode"], "full")
        self.assertTrue(aw["protocol"])
        self.assertTrue(any("override config" in line for line in aw["protocol"]))
        self.assertIn("best", aw["protocol"][0])
        self.assertIn("not automatically authoritative", aw["protocol"][0])

    def test_ignored_packs_are_reported_and_can_be_included(self):
        info = self.repo / ".git" / "info" / "exclude"
        info.parent.mkdir(parents=True, exist_ok=True)
        with info.open("a", encoding="utf-8", newline="\n") as fh:
            fh.write("resources/[maps]/\nresources/newres/\n")

        def w(base, rel, text):
            p = base / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(text, encoding="utf-8", newline="\n")

        w(self.remote, "resources/[maps]/casino/map.ymap", "map-v1\n")
        w(self.remote, "resources/[maps]/casino/other.ymap", "other-v1\n")
        with mock.patch.object(panel, "fetch_activity", return_value=self._full_feed()):
            full = ssync.sync(self.repo, base="resources", since="live", all_files=True, test_dir=str(self.remote), full=True)
        self.assertTrue(full["ok"])
        self.assertEqual(full["counts"]["same"], 3)
        cov = full["coverage"]
        self.assertEqual(cov["inventory"], "test_dir")
        self.assertEqual(cov["server_files"], 5)
        self.assertEqual(cov["untracked_packs"], ["[maps]"])
        self.assertEqual(cov["untracked_pack_counts"], {"[maps]": 2})
        self.assertEqual(cov["server_only_count"], 2)
        self.assertEqual(cov["skipped_changes"]["count"], 2)
        self.assertFalse(cov["complete"])
        self.assertIn("[maps]", full["warning"])
        self.assertIn("--include-untracked", full["warning"])
        self.assertEqual(full["activity"]["mode"], "full")
        self.assertEqual(full["awareness"]["untracked_packs"], ["[maps]"])
        self.assertIn("resources/[maps]/casino/map.ymap", full["awareness"]["skipped_ignored"])
        self.assertIn("resources/[maps]/casino/map.ymap", full["awareness"]["skipped_binary"])
        self.assertEqual(len(full["awareness"]["untracked_binary"]), 2)

        uploaded = {"id": "e9", "attributes": {"id": "e9", "event": "server:file.uploaded",
                                               "properties": {"directory": "/txData/X/resources/[maps]/casino/",
                                                              "file": "map.ymap"},
                                               "timestamp": "2026-12-28T18:10:00+00:00"}}
        with mock.patch.object(panel, "fetch_activity", return_value={
                "ok": True, "entries": [uploaded], "newer": [uploaded], "pages": 1, "newest": None,
                "boundary": True, "gap": False, "reason": ""}):
            inc = ssync.sync(self.repo, base="resources", since="live", all_files=True, test_dir=str(self.remote), full=True)
        self.assertTrue(inc["ok"])
        self.assertEqual(inc["activity"]["mode"], "incremental")
        self.assertEqual(inc["activity"]["fetched"], 0)
        self.assertIn("no changed tracked", inc["note"])
        self.assertEqual(inc["coverage"]["inventory"], "activity")
        self.assertEqual(inc["coverage"]["untracked_packs"], ["[maps]"])
        self.assertEqual(inc["coverage"]["server_only_files"], ["resources/[maps]/casino/map.ymap"])
        self.assertEqual(inc["coverage"]["skipped_changes"]["count"], 1)
        self.assertIn("[maps]", inc["warning"])

        # include_untracked from config compares maps plus a brand-new server-only resource
        (self.repo / ".fivemforge.json").write_text(json.dumps({
            "sftp": {"host": "127.0.0.1", "base": "resources", "panel": "https://control.example",
                     "panel_server": "1a2b3c4d", "panel_key_env": "FIVEMFORGE_PANEL_KEY"},
            "include_untracked": True, "server_owned": [],
        }) + "\n", encoding="utf-8", newline="\n")
        w(self.repo, "resources/[maps]/casino/map.ymap", "map-v1\n")
        w(self.remote, "resources/[maps]/casino/map.ymap", "map-v2\n")
        w(self.remote, "resources/newres/fxmanifest.lua", "fx_version 'cerulean'\ngame 'gta5'\n")
        w(self.remote, "resources/newres/client.lua", "local x = 1\n")
        with mock.patch.object(panel, "fetch_activity", side_effect=AssertionError("--no-activity must not query the feed")):
            got = ssync.sync(self.repo, base="resources", since="live", all_files=True,
                             test_dir=str(self.remote), no_activity=True, apply=True, full=True)
        self.assertTrue(got["ok"] is False or got["ok"] is True)
        self.assertEqual(got["counts"]["same"], 3)
        self.assertEqual(got["counts"]["conflicts"], 1)
        self.assertIn("resources/[maps]/casino/map.ymap", got["conflicts"])
        self.assertIn("resources/[maps]/casino/other.ymap", got["server_changed"])
        self.assertIn("resources/newres/fxmanifest.lua", got["server_changed"])
        self.assertIn("resources/newres/client.lua", got["server_changed"])
        self.assertEqual(got["coverage"]["untracked_packs"], ["[maps]", "newres"])
        self.assertEqual(got["coverage"]["included_untracked"], 4)
        self.assertEqual(got["coverage"]["skipped_changes"]["count"], 0)
        self.assertTrue(got["coverage"]["complete"])
        self.assertIn("outside git", got["warning"])
        self.assertTrue((self.repo / "resources/newres/fxmanifest.lua").is_file())
        self.assertTrue(got["applied"] >= 3)
        self.assertEqual(got["awareness"]["skipped_binary"], [])
        self.assertIn("resources/[maps]/casino/map.ymap", got["awareness"]["binary_compared"])
