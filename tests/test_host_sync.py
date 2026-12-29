"""host sync: what somebody else changed on the server, what is only an old copy, and what may not get lost before the next upload."""
from __future__ import annotations

import unittest
from pathlib import Path

import test_host as host
from test_host import SHOP

from fivemforge.server import compare, oldcopy, texts
from fivemforge.util import ForgeError


class Sync(host.Hosted):
    LONG = "".join(f"line {i}\n" for i in range(1, 21))

    def repaired(self) -> None:
        """Version 1 with a mistake, version 2 repairs it; both were uploaded."""
        self.edit(shop_lua=self.LONG)
        self.push()
        self.edit(shop_lua=self.LONG.replace("line 5\n", "line 5 repaired\n"))
        self.push()

    def test_an_old_copy_brings_no_repaired_mistake_back(self):
        self.repaired()
        self.put("shop.lua", self.LONG.replace("line 15\n", "line 15 of a friend\n"), self.far)
        r = self.sync(all_files=True, apply=True)
        self.assertTrue(r["ok"], r)
        self.assertEqual((r["old_copy"], r["merged_clean"]), ([SHOP + "shop.lua"], [SHOP + "shop.lua"]))
        self.assertIn("change", r["older_version"][SHOP + "shop.lua"])
        self.assertEqual(self.local("shop.lua"), self.LONG.replace("line 5\n", "line 5 repaired\n").replace("line 15\n", "line 15 of a friend\n"))
        with self.assertRaises(ForgeError) as e:
            self.push()
        self.assertIn("not committed", str(e.exception))
        self.commit("from the server")
        up = self.push()
        self.assertTrue(up["ok"], up)
        self.assertEqual(self.on_server("shop.lua"), self.local("shop.lua"))

    def test_an_old_version_line_for_line_is_named_and_ours_stays(self):
        self.repaired()
        self.put("shop.lua", self.LONG, self.far)
        look = self.sync(all_files=True)
        self.assertEqual(look["reverted"], [SHOP + "shop.lua"])
        self.assertNotIn("server_changed", look)
        r = self.sync(all_files=True, apply=True)
        self.assertEqual((r["applied"], "pending" in r), (0, False))
        self.assertIn("repaired", self.local("shop.lua"))
        self.assertEqual(self.push()["files"], [SHOP + "shop.lua"], "the next upload repairs it again")
        self.assertIn("repaired", self.on_server("shop.lua"))
        self.put("shop.lua", self.LONG, self.far)
        taken = self.sync(all_files=True, apply=True, accept=[SHOP + "shop.lua"])
        self.assertEqual((taken["accepted"], self.local("shop.lua")), ([SHOP + "shop.lua"], self.LONG))

    def test_looking_writes_nothing_and_apply_with_dry_run_is_refused(self):
        self.put("server.lua", "return 7\n", self.far)
        before = self.git("for-each-ref")
        r = self.sync(all_files=True, dry_run=True)
        self.assertEqual((r["server_changed"], self.local("server.lua"), self.git("for-each-ref")), ([SHOP + "server.lua"], "return 1\n", before))
        self.assertIn("--all", r["next"])
        with self.assertRaises(ForgeError):
            self.sync(apply=True, dry_run=True)
        self.assertEqual(self.local("server.lua"), "return 1\n")

    def test_taking_a_change_needs_a_commit_before_the_next_upload(self):
        self.put("server.lua", "return 7\n", self.far)
        r = self.sync(all_files=True, apply=True)
        self.assertEqual((r["applied_files"], self.local("server.lua")), ([SHOP + "server.lua"], "return 7\n"))
        self.assertIn("return 1", Path(r["backup"], SHOP, "server.lua").read_text())
        self.git("checkout", "--", ".")     # thrown away by mistake: an upload would now take his change away
        self.edit(other_lua="return 'x'\n")
        with self.assertRaises(ForgeError) as e:
            self.push()
        self.assertEqual(e.exception.extra["not_committed"], [SHOP + "server.lua"])
        self.sync(all_files=True, apply=True)
        self.commit()
        self.assertTrue(self.push()["ok"])
        self.assertEqual((self.on_server("server.lua"), self.on_server("other.lua")), ("return 7\n", "return 'x'\n"))

    def test_conflict_marks_never_go_up(self):
        self.edit(server_lua="return 2\n")
        self.put("server.lua", "return 7\n", self.far)
        r = self.sync(apply=True)
        self.assertFalse(r["ok"])
        self.assertIn(">>>>>>> server", self.local("server.lua"))
        self.commit()
        with self.assertRaises(ForgeError) as e:
            self.push()
        self.assertEqual(e.exception.extra["with_marks"], [SHOP + "server.lua"])
        self.edit(server_lua="return 9\n")
        self.assertTrue(self.push()["ok"])
        self.assertEqual(self.on_server("server.lua"), "return 9\n")

    def test_keep_mine_and_files_deleted_on_the_server(self):
        self.edit(server_lua="return 2\n")
        self.put("server.lua", "return 7\n", self.far)
        r = self.sync(apply=True, keep=[SHOP + "server.lua"])
        self.assertEqual((r["ok"], self.local("server.lua")), (True, "return 2\n"))
        self.assertTrue(self.push()["ok"])
        self.put("server.lua", None, self.far)
        gone = self.sync(all_files=True, apply=True)
        self.assertEqual(gone["missing_on_server"], [SHOP + "server.lua"])
        self.assertTrue(self.push()["ok"])
        self.assertEqual(self.on_server("server.lua"), "return 2\n")
        self.put("server.lua", None, self.far)
        self.sync(all_files=True, apply=True, accept=[SHOP + "server.lua"])
        self.assertFalse((self.repo / SHOP / "server.lua").exists())

    def test_the_first_look_sets_the_bookmark(self):
        self.git("tag", "-d", "live")
        with self.assertRaises(ForgeError) as e:
            self.push()
        self.assertIn("host sync", e.exception.next)
        r = self.sync(apply=True)
        self.assertEqual((r["ok"], r["counts"], self.git("rev-parse", "live")), (True, {"same": 2}, self.git("rev-parse", "HEAD")))
        self.git("tag", "-d", "live")
        self.put("server.lua", "return 7\n", self.far)
        self.assertIn("pending", self.sync(apply=True))
        self.commit()
        self.assertEqual(self.push()["total"], 0)
        self.assertEqual(self.git("show", f"live:{SHOP}server.lua"), "return 7")


class Pieces(unittest.TestCase):
    def test_texts(self):
        self.assertTrue(texts.same(b"a\r\nb\r\n", b"a\nb\n"))
        self.assertFalse(texts.same(b"\x00\r\n", b"\x00\n"))
        self.assertEqual(texts.like(b"a\nb\n", b"x\r\ny\r\n"), b"a\r\nb\r\n")
        merged, conflicts, _ = texts.merge(b"1\n2\n3\n4\n5\n", b"1\r\n2\r\n3\r\n4\r\nfive\r\n", b"one\n2\n3\n4\n5\n")
        self.assertEqual((merged, conflicts), (b"one\r\n2\r\n3\r\n4\r\nfive\r\n", 0))

    def test_every_verdict(self):
        version = oldcopy.Version("c" * 40, "2026-01-01", "x", "b")
        cases = {
            "same": (b"1", b"1", b"0"), "server_changed": (b"1", b"2", b"1"), "local_changed": (b"2", b"1", b"1"), "only_local": (b"1", None, None),
            "missing_on_server": (b"1", None, b"1"), "removed_here": (None, b"1", b"1"), "conflicts": (b"1", b"2", b"0"), "reverted": (b"2", b"0", b"1"),
        }
        old = {"reverted": oldcopy.Origin(version, b"0", True)}
        got = compare.classify(list(cases), *({n: c[i] for n, c in cases.items()} for i in range(3)), old)
        self.assertEqual({n: [g for g, names in got.groups.items() if n in names] for n in cases}, {n: [n] for n in cases})


if __name__ == "__main__":
    unittest.main()
