"""Code in guides is code: every Lua block passes `check`, and guides marked `runs: yes` run in the simulator.

A block starts with `-- client`, `-- server` or `-- shared`. Blocks that start otherwise (a line of config, a fragment) are only compiled.
"""
import re
import sys
import unittest

from support import ROOT, Temp, needs, run

sys.path.insert(0, str(ROOT / "src"))
from fivemforge import guides  # noqa: E402

LIBS = {"lib|cache|locale": "shared_script '@ox_lib/init.lua'", "MySQL": "server_script '@oxmysql/lib/MySQL.lua'"}  # what a guide's code is allowed to expect
BLOCK = re.compile(r"^```lua\n(.*?)^```", re.S | re.M)


def blocks(topic):
    out = []
    for i, code in enumerate(BLOCK.findall(guides.guides()[topic]["body"])):
        side = re.match(r"--\s*(client|server|shared)\b", code)
        out.append((i, side[1] if side else None, code))
    return out


class GuideCode(Temp):
    def build(self, topic):
        """One resource with a file per block, or None when the guide has no sided block."""
        files = {f"{side}/{i:02}.lua": code for i, side, code in blocks(topic) if side}
        if not files:
            return None
        text = "\n".join(files.values())
        libs = [line for word, line in LIBS.items() if re.search(rf"\b(?:{word})\b", text)]
        manifest = "\n".join([*libs, ""]) + "".join(f"{side}_scripts {{ '{side}/*.lua' }}\n" for side in ("shared", "client", "server") if any(f.startswith(side) for f in files))
        if any("SendNUIMessage" in code or "SetNuiFocus" in code for code in files.values()):
            files["web/index.html"] = "<p>page</p>\n"
            manifest += "ui_page 'web/index.html'\nfiles { 'web/index.html' }\n"
        return self.resource(f"resources/{topic.replace('-', '_')}", files, manifest)

    def test_every_block_passes_check(self):
        for topic in guides.guides():
            path = self.build(topic)
            if path:
                with self.subTest(topic):
                    r = run("check", path, "--level", "error", code=None)
                    self.assertEqual([f"{f['at']} {f['rule']} {f['message']}" for f in r.get("findings", [])], [], topic)

    @needs("sim")
    def test_marked_guides_run(self):
        ran = 0
        for f in sorted((ROOT / "src/fivemforge/knowledge/guides").glob("*.md")):
            head = f.read_text(encoding="utf-8").split("\n---\n")[0]
            if re.search(r"^runs:\s*yes", head, re.M):
                with self.subTest(f.stem):
                    r = run("boot", self.build(f.stem), "--players", 1, "--seconds", 5, code=None)
                    self.assertEqual(r.get("errors", []), [])
                    self.assertEqual(r["_exit"], 0, r)
                    ran += 1
        self.assertGreater(ran, 0)


if __name__ == "__main__":
    unittest.main()
