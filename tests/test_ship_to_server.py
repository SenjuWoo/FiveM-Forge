"""push, deploy-plan and devcopy: what must never happen to the files of somebody else."""
import hashlib
import http.server
import json
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

from support import ROOT, Temp, run

sys.path.insert(0, str(ROOT / "src"))
from fivemforge.server import changes, devcopy, logs, push  # noqa: E402
from fivemforge.server.cfg import mask  # noqa: E402
from fivemforge.util import ForgeError  # noqa: E402


def _text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")


class Repo(Temp):
    """A git work copy with the tag `live` and one commit after it."""

    def git(self, *args, at=None):
        return subprocess.run(["git", "-C", str(at or self.repo), *args], check=True, capture_output=True).stdout.decode()

    def start(self, inside=""):
        self.top = self.dir / "repo"
        self.repo = self.top / inside if inside else self.top
        self.repo.mkdir(parents=True)
        self.git("init", at=self.top)
        for k, v in (("user.email", "t@example.invalid"), ("user.name", "Test"), ("core.autocrlf", "false")):
            self.git("config", k, v, at=self.top)
        self.shop = self.repo / "resources" / "[local]" / "shop"
        _text(self.shop / "fxmanifest.lua", "fx_version 'cerulean'\ngame 'gta5'\nserver_script 'server.lua'\n")
        _text(self.shop / "server.lua", "return 1\n")

    def commit(self, tag=""):
        self.git("add", "-A", at=self.top)
        self.git("commit", "-m", "x", at=self.top)
        if tag:
            self.git("tag", tag, at=self.top)


class Sorting(Repo):
    def test_brackets_in_server_owned_are_a_folder_name(self):
        rel = "resources/[arena]/doors/data/calibration.json"
        for pattern in ("resources/[arena]/doors/data/*.json", "resources/[arena]/doors", "*/data/calibration.json", "calibration.json", "resources/[arena]/*", "data"):
            self.assertTrue(changes.owned(rel, [pattern]), pattern)
        for pattern in ("resources/a/doors/*", "resources/[arena]/door", "dat", "ibration.json"):
            self.assertFalse(changes.owned(rel, [pattern]), pattern)

    def test_broken_profile_is_an_error_not_no_protection(self):
        self.start()
        self.commit("live")
        for text in ('{"server_owned": ["a"],}', '{"server_owned": "a"}', "[]"):
            _text(self.repo / ".fivemforge.json", text)
            self.assertFalse(run("server", "deploy-plan", self.repo, "--since", "live", code=2)["ok"])
            self.assertFalse(run("server", "push", "--server", self.repo, "--base", "resources", "--dry-run", code=2)["ok"])

    def test_working_lists_files_of_new_folders_and_both_ends_of_a_rename(self):
        self.start()
        self.commit()
        _text(self.repo / "resources/bank/fxmanifest.lua", "fx_version 'cerulean'\ngame 'gta5'\n")
        _text(self.repo / "resources/bank/sql/a b.sql", "SELECT 1;\n")
        self.git("mv", "resources/[local]/shop/server.lua", "resources/[local]/shop/main.lua")
        r = run("server", "deploy-plan", self.repo, "--since", "working", code=0)
        self.assertEqual(r["new_files"], ["resources/[local]/shop/main.lua", "resources/bank/fxmanifest.lua", "resources/bank/sql/a b.sql"])
        self.assertEqual(r["deleted"], ["resources/[local]/shop/server.lua"])

    def test_server_in_a_part_of_a_repository(self):
        self.start("servers/one")
        self.commit("live")
        _text(self.shop / "server.lua", "return 2\n")
        self.commit()
        r = run("server", "deploy-plan", self.repo, "--since", "live", "--out", self.dir / "stage", code=0)
        self.assertEqual(r["safe_files"], ["resources/[local]/shop/server.lua"])
        self.assertEqual((self.dir / "stage/resources/[local]/shop/server.lua").read_text(), "return 2\n")

    def test_a_removed_resource_is_named_as_removed(self):
        self.start()
        _text(self.repo / "resources/old/fxmanifest.lua", "fx_version 'cerulean'\ngame 'gta5'\n")
        self.commit("live")
        shutil.rmtree(self.repo / "resources/old")
        self.commit()
        r = run("server", "deploy-plan", self.repo, "--since", "live", code=0)
        self.assertEqual((r["deleted"], r["not_for_the_server"]), (["resources/old/fxmanifest.lua"], []))
        self.assertIn("stop old", r["restart_commands"])
        self.assertFalse(r["live_push_ok"])
        self.assertTrue(r["live_push_blockers"])

    def test_co_dependents_validation(self):
        self.start()
        self.commit("live")
        _text(self.repo / ".fivemforge.json", '{"co_dependents": {"shop": "bad"}}')
        with self.assertRaises(ForgeError):
            changes.profile(self.repo)
        _text(self.repo / ".fivemforge.json", '{"co_dependents": {"shop": ["my_shops", "my_hud"]}}')
        self.assertEqual(changes.co_dependents_for(self.repo, ["SHOP"]), ["my_hud", "my_shops"])

    def test_deploy_plan_live_push_classification(self):
        self.start()
        _text(self.repo / ".fivemforge.json", '{"co_dependents": {"shop": ["my_shops"]}, "full_restart_resources": ["big_core"]}')
        self.commit("live")
        # 1) Plain script edit -> live_push_ok=True, needs_refresh=False, needs_empty_server=False
        _text(self.shop / "server.lua", "return 2\n")
        self.commit()
        p1 = run("server", "deploy-plan", self.repo, "--since", "live", code=0)
        self.assertTrue(p1["live_push_ok"])
        self.assertFalse(p1["needs_refresh"])
        self.assertFalse(p1["needs_empty_server"])
        self.assertEqual(p1["co_dependents"], ["my_shops"])
        self.assertIn("mailbox push", p1["recommended"])

        # 2) Streamed asset -> live_push_ok=True, needs_empty_server=True
        _text(self.shop / "stream/prop.ydr", "RSC7")
        self.commit()
        p2 = run("server", "deploy-plan", self.repo, "--since", "live", code=0)
        self.assertTrue(p2["live_push_ok"])
        self.assertTrue(p2["needs_empty_server"])
        self.assertIn("0 players", p2["recommended"])

        # 3) full_restart_resources hit -> live_push_ok=False
        _text(self.repo / "resources/big_core/fxmanifest.lua", "fx_version 'cerulean'\ngame 'gta5'\n")
        self.commit()
        p3 = run("server", "deploy-plan", self.repo, "--since", "live", code=0)
        self.assertFalse(p3["live_push_ok"])
        self.assertIn("big_core", " ".join(p3["live_push_blockers"]))
        self.assertIn("server push", p3["recommended"])

    def test_the_stage_holds_head_and_nothing_of_an_earlier_plan(self):
        self.start()
        _text(self.shop / "a.lua", "return 'a'\n")
        self.commit("live")
        _text(self.shop / "a.lua", "return 'b'\n")
        self.commit("one")
        stage = self.dir / "stage"
        run("server", "deploy-plan", self.repo, "--since", "live", "--out", stage, code=0)
        _text(self.shop / "server.lua", "return 2\n")
        self.commit()
        _text(self.shop / "server.lua", "half written")
        r = run("server", "deploy-plan", self.repo, "--since", "one", "--out", stage, code=0)
        self.assertEqual((stage / "resources/[local]/shop/server.lua").read_text(), "return 2\n")
        self.assertFalse((stage / "resources/[local]/shop/a.lua").exists())
        self.assertEqual(r["not_committed"], ["resources/[local]/shop/server.lua"])
        _text(self.dir / "mine/notes.txt", "keep")
        run("server", "deploy-plan", self.repo, "--since", "one", "--out", self.dir / "mine", code=2)
        self.assertEqual((self.dir / "mine/notes.txt").read_text(), "keep")

    def test_long_lists_are_cut_with_their_number(self):
        self.start()
        self.commit("live")
        for i in range(200):
            _text(self.shop / f"client/some_rather_long_file_name_{i:03d}.lua", "return\n")
        self.commit()
        r = run("server", "push", "--server", self.repo, "--base", "resources", "--dry-run", code=0)
        self.assertLess(len(json.dumps(r)), 8000)
        self.assertEqual(r["total"], 200)
        self.assertIn("not_shown", r)

    def test_since_and_port_are_taken_as_typed(self):
        self.start()
        self.commit("live")
        with mock.patch.object(push, "push", return_value={"ok": True}) as p:
            run("server", "push", "a@b", "--server", self.repo, "--base", "r", "--since", "HEAD~1", "--port", 30120, code=0)
            run("server", "push", "a@b", "--server", self.repo, "--base", "r", code=0)
        # the first push remembered the address and its typed port; the second needs no address and reuses it
        self.assertEqual([(c.kwargs["since"], c.kwargs["port"]) for c in p.call_args_list], [("HEAD~1", 30120), ("live", 30120)])


def _has_sftp() -> bool:
    try:
        push._find_sftp()
        push._find_sftp_server()
        return True
    except ForgeError:
        return False


@unittest.skipUnless(_has_sftp(), "needs sftp and sftp-server")
class Rehearsal(Repo):
    def setUp(self):
        super().setUp()
        self.start()
        self.far = Path(tempfile.mkdtemp(prefix="forge far "))
        self.addCleanup(shutil.rmtree, self.far, ignore_errors=True)
        self.there = self.far / "resources" / "[local]" / "shop"
        _text(self.there / "server.lua", "return 1\n")

    def go(self, **kw):
        return push.push(self.repo, base=kw.pop("base", "resources"), since="live", test_dir=str(self.far), **kw)

    def test_new_file_does_not_overwrite_one_made_on_the_server(self):
        self.commit("live")
        _text(self.shop / "extra.lua", "return 'ours'\n")
        self.commit()
        _text(self.there / "extra.lua", "return 'theirs'\n")
        r = self.go()
        self.assertFalse(r["ok"])
        self.assertEqual(r["foreign_changes"], ["resources/[local]/shop/extra.lua"])
        self.assertEqual((self.there / "extra.lua").read_text(), "return 'theirs'\n")

    def test_new_folders_spaces_and_other_alphabets(self):
        self.commit("live")
        names = ["html/img/my logo.txt", "html/img/it's #1.txt", "data/Größe.txt", "data/имя.txt"]
        for n in names:
            _text(self.shop / n, n)
        self.commit()
        r = self.go(base="/resources")
        self.assertTrue(r["ok"], r)
        for n in names:
            self.assertEqual((self.there / n).read_text(encoding="utf-8"), n)

    def test_a_neighbour_whose_name_differs_in_one_character(self):
        _text(self.shop / "cfg 1.lua", "return 1\n")
        _text(self.shop / "cfg_1.lua", "return 'other'\n")
        self.commit("live")
        shutil.copytree(self.repo / "resources", self.far / "resources", dirs_exist_ok=True)
        _text(self.shop / "cfg 1.lua", "return 2\n")
        _text(self.shop / "my file.lua", "return 3\n")
        self.commit()
        _text(self.far / "resources/[local]/shop/my_file.lua", "return 'of the server'\n")
        r = self.go()
        self.assertTrue(r["ok"], r)
        self.assertEqual("return 2\n", (self.far / "resources/[local]/shop/cfg 1.lua").read_text())
        self.assertEqual("return 'other'\n", (self.far / "resources/[local]/shop/cfg_1.lua").read_text())

    def test_missing_first_file_and_many_missing_ones_answer_at_once(self):
        for i in range(400):
            _text(self.shop / f"a{i:03d}.lua", "return 1\n")
        self.commit("live")
        for i in range(400):
            _text(self.shop / f"a{i:03d}.lua", "return 2\n")
        self.commit()
        with mock.patch.object(push, "SLOWEST", 1e9):
            r = self.go()
        self.assertFalse(r["ok"])
        self.assertEqual(len(r["not_on_the_server"]), 30)
        self.assertIn("NOTHING UPLOADED", r["error"])

    def test_undo_says_what_stays(self):
        self.commit("live")
        _text(self.shop / "server.lua", "return 2\n")
        _text(self.shop / "extra.lua", "return 3\n")
        self.commit()
        self.assertTrue(self.go()["ok"])
        r = self.go(undo=True)
        self.assertTrue(r["ok"], r)
        self.assertEqual(r["stays_on_the_server"], ["resources/[local]/shop/extra.lua"])
        self.assertEqual((self.there / "server.lua").read_text(), "return 1\n")

    def test_a_base_that_git_bash_rewrote(self):
        self.commit("live")
        with self.assertRaisesRegex(ForgeError, "folder of this PC"):
            self.go(base="C:/Program Files/Git/resources")

    def test_a_base_outside_the_rehearsal_is_refused(self):
        self.commit("live")
        _text(self.shop / "server.lua", "return 2\n")
        self.commit()
        with self.assertRaises(ForgeError):
            self.go(base="../resources")


class Waiting(unittest.TestCase):
    def serve(self, code):
        class H(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                self.send_response(code)
                self.end_headers()

            def log_message(self, *a):
                pass

        s = http.server.HTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=s.serve_forever, daemon=True).start()
        self.addCleanup(s.server_close)
        self.addCleanup(s.shutdown)
        return f"http://127.0.0.1:{s.server_port}/dynamic.json"

    def test_any_answer_means_running(self):
        for code in (200, 429, 503):
            self.assertIs(push._is_running(self.serve(code)), True)

    def test_a_server_that_takes_the_connection_and_says_nothing_runs(self):
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            s.listen(5)
            url = f"http://127.0.0.1:{s.getsockname()[1]}/dynamic.json"
            with mock.patch.object(push.urllib.request, "urlopen", side_effect=TimeoutError):
                self.assertTrue(push._is_running(url))

    def test_a_server_that_never_stops_ends_the_wait(self):
        with self.assertRaises(ForgeError):
            push._wait_for_stop(self.serve(500), within=0.1, pause=0.05)

    def test_an_address_without_http_is_refused_at_once(self):
        with self.assertRaises(ForgeError):
            push._check_info("127.0.0.1:30120/dynamic.json")


class Clone(Temp):
    def server(self):
        self.resource("src/resources/[core]/zcore", {"server.lua": "print(1)\n"})
        self.resource("src/resources/[core]/ashop", {"server.lua": "print(1)\n"})
        self.resource("src/resources/[old]/unused", {"server.lua": "print(1)\n"})
        self.write("src/server.cfg", "\n".join([
            'endpoint_add_tcp "0.0.0.0:30120"', "sv_enforceGameBuild 3095", 'setr shop:tax "7"', 'set discord_webhook "https://discord.com/api/webhooks/1/' + "a" * 60 + '"',
            'set steam_webApiKey "ABCDEF0123456789"', "add_ace group.admin command allow", "add_principal identifier.license:abc group.admin",
            "ensure zcore", "ensure ashop"]) + "\n")
        return self.dir / "src"

    def test_force_never_removes_the_original(self):
        src = self.server()
        for a, b in ((src, src), (src / "resources", src), (src, src / "resources"), (src, src / "copy"), (src, src.parent)):
            r = run("server", "devcopy", a, "--out", b, "--force", code=2)
            self.assertFalse(r["ok"])
        self.assertTrue((src / "resources/[core]/zcore/server.lua").is_file())
        self.write("mine/notes.txt", "keep")
        run("server", "devcopy", src, "--out", self.dir / "mine", "--force", code=2)
        self.assertTrue((self.dir / "mine/notes.txt").is_file())

    def test_the_clone_starts_what_the_original_starts(self):
        r = run("server", "devcopy", self.server(), "--out", self.dir / "dev", code=0)
        text = (self.dir / "dev/server.cfg").read_text(encoding="utf-8")
        self.assertLess(text.index("ensure zcore"), text.index("ensure ashop"))
        self.assertNotIn("ensure unused", text)
        self.assertEqual(r["not_started_like_the_original"], ["unused"])
        for line in ("sv_enforceGameBuild 3095", "setr shop:tax 7", "add_ace group.admin command allow"):
            self.assertIn(line, text)
        for secret in ("webhooks", "ABCDEF", "license:abc", "0.0.0.0"):
            self.assertNotIn(secret, text)
        self.assertIn("secrets.cfg", (self.dir / "dev/.gitignore").read_text(encoding="utf-8"))

    def test_a_renewal_replaces_what_it_wrote_and_nothing_else(self):
        src, dev = self.server(), self.dir / "dev"
        self.resource("src/resources/[paid]/locked", {"server.lua": "x", ".fxap": "x"})
        self.write("src/resources/[core]/ashop/gone.lua", "print(1)")
        run("server", "devcopy", src, "--out", dev, code=0)
        shop = dev / "resources/[core]/ashop"
        self.write("dev/resources/[paid]/locked/fxmanifest.lua", "mine")
        self.write("dev/resources/[core]/ashop/my_own.lua", "mine")
        self.write("dev/resources/[core]/ashop/server.lua", "my change, longer than before")
        self.write("dev/resources/[core]/ashop/later.lua", "mine first")
        self.write("src/resources/[core]/ashop/later.lua", "print('later')")
        (src / "resources/[core]/ashop/gone.lua").unlink()
        r = run("server", "devcopy", src, "--out", dev, "--force", code=0)
        self.assertEqual("mine", (dev / "resources/[paid]/locked/fxmanifest.lua").read_text())
        self.assertEqual("mine", (shop / "my_own.lua").read_text())
        self.assertEqual("print(1)", (shop / "server.lua").read_text().strip())
        self.assertFalse((shop / "gone.lua").exists())
        kept = {p.name: p.read_text() for p in (dev / ".forge-devcopy-aside").rglob("*.lua")}
        self.assertEqual({"server.lua": "my change, longer than before", "later.lua": "mine first"}, kept)
        self.assertIn("later.lua", " ".join(r["warnings"]))
        again = run("server", "devcopy", src, "--out", dev, "--force", code=0)
        self.assertNotIn("had to make room", " ".join(again.get("warnings", [])))

    def test_keys_passwords_and_players_stay_out(self):
        src = self.server()
        with (src / "server.cfg").open("a", encoding="utf-8") as f:
            f.write("".join(f'set {n} "{v}"\n' for n, v in (("tebex_key", "k111"), ("db_pwd", "p222"), ("admin_pass", "p333"), ("hash_salt", "s444"),
                                                            ("shop:api_key", "k555"), ("admins", "steam:110000100000666"), ("menu:keys", "F2"))))
        run("server", "devcopy", src, "--out", self.dir / "dev", code=0)
        text = (self.dir / "dev/server.cfg").read_text(encoding="utf-8")
        for secret in ("k111", "p222", "p333", "s444", "k555", "00666"):
            self.assertNotIn(secret, text)
        self.assertIn("menu:keys", text)

    def test_a_linked_clone_can_be_made_again_and_removed(self):
        src = self.dir / "src & co"
        self.resource("src & co/resources/cars", {"stream/a.ytd": "x"})
        for args in ((), ("--force",)):
            r = run("server", "devcopy", src, "--out", self.dir / "dev", "--link-streams", *args, code=0)
            self.assertEqual(r["linked_streams"], 1)
        devcopy._remove(self.dir / "dev")
        self.assertFalse((self.dir / "dev").exists())
        self.assertTrue((src / "resources/cars/stream/a.ytd").is_file())


class BatchManifest(Repo):
    def test_push_dry_run_reports_one_manifest_for_the_whole_batch(self):
        self.start()
        self.commit("live")
        _text(self.shop / "server.lua", "return 2\n")
        _text(self.shop / "new.lua", "return 3\n")
        self.git("add", "-A", at=self.top)
        self.commit()
        r = run("server", "push", "--server", self.repo, "--base", "resources", "--dry-run", code=0)
        m = r["manifest"]
        self.assertEqual((m["format"], m["root"], m["target_root"], m["count"]), ("fivemforge-push-manifest/1", "resources", "resources", 2))
        rows = {row["path"]: row for row in m["files"]}
        self.assertEqual(set(rows), {"resources/[local]/shop/server.lua", "resources/[local]/shop/new.lua"})
        self.assertEqual(rows["resources/[local]/shop/server.lua"]["remote"], "resources/[local]/shop/server.lua")
        self.assertEqual(rows["resources/[local]/shop/server.lua"]["size"], len(b"return 2\n"))
        self.assertEqual(rows["resources/[local]/shop/server.lua"]["sha256"], hashlib.sha256(b"return 2\n").hexdigest())
        self.assertEqual(rows["resources/[local]/shop/new.lua"]["sha256"], hashlib.sha256(b"return 3\n").hexdigest())
        self.assertEqual(m["total_bytes"], len(b"return 2\n") + len(b"return 3\n"))
        self.assertEqual(m["paths"], [row["path"] for row in m["files"]])
        self.assertEqual(len(m["sha256"]), 64)
        self.assertIn(m["id"], m["summary"])
        self.assertIn("2 file(s)", m["summary"])
        again = run("server", "push", "--server", self.repo, "--base", "resources", "--dry-run", code=0)
        self.assertEqual(again["manifest"]["sha256"], m["sha256"])


class LogsAndMasks(unittest.TestCase):
    def test_names_with_dots_and_a_second_attempt(self):
        v = logs.problems(["Couldn't start resource PolyZone-2.6.1.", "Couldn't start resource shop.", "Started resource shop"])["verdict"]
        self.assertEqual([r["resource"] for r in v["not_started"]], ["PolyZone-2.6.1"])

    def test_secrets_the_mask_let_through(self):
        for text, secret in (('password="my secret"', "my secret"), ('steam_webApiKey "ABC123DEF"', "ABC123"), ("Authorization: Bearer abc.def-1", "abc.def"),
                             ("mysql://root:p@ss@127.0.0.1/db", "p@ss"), ('"password": "hunter two"', "hunter"), ('set my_token "a b"', "a b")):
            self.assertNotIn(secret, mask(text), text)
        for text in ("Access denied for user 'root'@'localhost' (using password: YES)", "unexpected token near 'end'"):
            self.assertEqual(mask(text), text)


if __name__ == "__main__":
    unittest.main()
