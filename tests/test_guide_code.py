"""Code in guides is code: every Lua block passes `check`, and guides marked `runs:` run in the simulator.

A block starts with `-- client`, `-- server` or `-- shared`; blocks that start otherwise (a manifest, a spec, a fragment) are only compiled.
`runs: yes` boots the guide's blocks as one resource, `runs: qbox` (or another framework) with that framework started before it. A guide with
sided blocks says `runs: no` when it cannot, for example because it shows parts of files that a command writes. Blocks in other languages are read by the reader of that language.
"""
import ast
import json
import re
import shutil
import subprocess
import sys
import unittest
import xml.etree.ElementTree as ET

from support import ROOT, Temp, needs, run

sys.path.insert(0, str(ROOT / "src"))
from fivemforge import guides
from fivemforge.server import txrecipe

LIBS = {"lib|cache|locale": "shared_script '@ox_lib/init.lua'", "MySQL": "server_script '@oxmysql/lib/MySQL.lua'"}  # what a guide's code is allowed to expect
BLOCK = re.compile(r"^```lua\n(.*?)^```", re.S | re.M)
OTHER = re.compile(r"^```(\w+)\n(.*?)^```", re.S | re.M)
READ_JS = "require('module').stripTypeScriptTypes(require('fs').readFileSync(0, 'utf8'))"  # reads JavaScript as well, and stops at what is neither


def runs(topic):
    """The value of `runs:` in the head of a guide."""
    head = (ROOT / f"src/fivemforge/knowledge/guides/{topic}.md").read_text(encoding="utf-8").split("\n---\n")[0]
    m = re.search(r"^runs:\s*(\w+)", head, re.M)
    return m[1] if m else ""


def others(*languages):
    for topic, guide in guides.guides().items():
        for i, (language, text) in enumerate(OTHER.findall(guide["body"])):
            if language in languages:
                yield f"{topic}, block {i + 1} ({language})", language, text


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
        for topic in guides.guides():
            if (how := runs(topic)) not in ("", "no"):
                with self.subTest(topic):
                    framework = [] if how == "yes" else ["--framework", how]
                    r = run("boot", self.build(topic), "--players", 1, "--seconds", 5, *framework, code=None)
                    self.assertEqual(r.get("errors", []), [])
                    self.assertEqual(r["_exit"], 0, r)
                    ran += 1
        self.assertGreater(ran, 40)

    def test_no_guide_keeps_quiet_about_its_code(self):
        quiet = {t for t in guides.guides() if not runs(t) and any(side for _, side, _ in blocks(t))}
        self.assertEqual(quiet, set(), "add `runs: yes` (or the framework) to its head")

    def test_the_other_lua_blocks_compile(self):
        row = re.compile(r"(?:\s*--[^\n]*\n)*\s*[\[{]")  # a row for a table of somebody else's file
        files = {f"{topic}_{i}.lua": f"return {{\n{code}}}" if row.match(code) else code for topic in guides.guides() for i, side, code in blocks(topic) if not side}
        self.assertGreater(len(files), 15)
        where = self.resource("loose", files, "server_scripts { '*.lua' }")
        found = run("check", where, "--level", "error", "--limit", 200, code=None)["findings"]
        self.assertEqual([f"{f['at']} {f['message']}" for f in found if f["rule"] == "SYNTAX"], [])
        self.write("loose/broken.lua", "local = 1\n")  # the check above would see it
        self.assertIn("SYNTAX", [f["rule"] for f in run("check", where, "--level", "error", code=1)["findings"]])

    def test_json_xml_python_and_recipes_can_be_read(self):
        read = {"json": json.loads, "xml": ET.fromstring, "python": ast.parse, "yaml": self.recipe}
        seen = 0
        for name, language, text in others(*read):
            with self.subTest(name):
                read[language](text)
                seen += 1
        self.assertGreater(seen, 15)

    def recipe(self, text):
        self.assertEqual([f for f in txrecipe.check(txrecipe.read(self.write("recipe.yaml", text))) if f.get("level") == "error"], [])

    @unittest.skipUnless(shutil.which("node"), "node is not installed")
    def test_scripts_of_pages_and_typescript_can_be_read(self):
        def read(text):
            return subprocess.run([shutil.which("node"), "--no-warnings", "-e", READ_JS], input=text, capture_output=True, text=True, encoding="utf-8")

        if read("let a: number = 1").returncode:
            self.skipTest("this node cannot read TypeScript")
        self.assertNotEqual(read("let = = 1").returncode, 0)
        for name, _, text in others("js", "ts"):
            with self.subTest(name):
                self.assertEqual((r := read(text)).returncode, 0, r.stderr[:600])


if __name__ == "__main__":
    unittest.main()
