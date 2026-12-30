"""The table enhanced-breaks and the rules made from it: files that show what GTA V Enhanced cannot do today."""
import unittest

from support import Temp, run

from fivemforge import data, lint
from fivemforge.lint import enhanced_state


class EnhancedState(Temp):
    def found(self, *path, edition="enhanced"):
        return {f["rule"] for f in run("check", *path, "--edition", edition, "--full")["findings"]}

    def test_files_of_a_resource(self):
        res = self.resource("pack", {"weapons.meta": "<CWeaponInfoBlob/>", "load/index.html": "<script>const handlers = { startInitFunction(d) {} }</script>"},
                            "files {'weapons.meta', 'load/index.html'}\ndata_file 'WEAPONINFO_FILE' 'weapons.meta'\nloadscreen 'load/index.html'\n")
        (res / "stream").mkdir()
        for name in ("w_ar_mine.ydr", "walk.mrf", "wall.ybn", *(f"jbib_{i:03}_u.yld" for i in range(8))):
            (res / "stream" / name).write_bytes(b"RSC7" + bytes(60))
        want = {"ENH-WEAPON-MODEL", "ENH-MOVE-NETWORK", "ENH-COLLISION-LATE", "ENH-CLOTH-POOL", "ENH-LOADSCREEN"}
        self.assertEqual(want, want & self.found(res))
        self.assertFalse({i for i in self.found(res, edition="legacy") if i.startswith("ENH-")})

    def test_every_row_has_a_rule_and_says_who_saw_it(self):
        lint.load()
        table = data.table("enhanced-breaks")
        for row in table.rows:
            r = dict(zip(table.columns, row))
            if r["id"] != "-":
                self.assertIn(r["id"], lint.RULES)
            self.assertTrue(r["seen_by"] and r["do"] and r["link"].startswith("https://github.com/citizenfx/rfc/discussions/"), r)
        self.assertGreater(len(enhanced_state.HERE), 10)
        self.assertIn("breaks", run("data", "enhanced-breaks", "hats", code=0)["columns"])


if __name__ == "__main__":
    unittest.main()
