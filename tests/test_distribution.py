"""The ways to get the forge: what a wheel brings along, and that every file says the same version and name."""
import json
import re
import subprocess
import sys
import unittest

from support import Temp

from fivemforge import __version__
from fivemforge.util import ROOT


class Distribution(Temp):
    def test_one_version_everywhere(self):
        server = json.loads((ROOT / "server.json").read_text(encoding="utf-8"))
        plugin = json.loads((ROOT / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8"))
        self.assertEqual({server["version"], server["packages"][0]["version"], plugin["version"]}, {__version__})
        self.assertLessEqual(len(server["description"]), 100)                  # the limit of the registry
        self.assertIn(f"<!-- mcp-name: {server['name']} -->", (ROOT / "README.md").read_text(encoding="utf-8"))  # how the registry knows the package is ours

    def test_what_the_wheel_brings_exists(self):
        text = (ROOT / "setup.py").read_text(encoding="utf-8")
        for name in re.findall(r'"([^"]+)"', re.search(r"BRING = \((.+)\)", text)[1]):
            self.assertTrue((ROOT / name).exists(), name)

    def test_the_server_starts_from_the_entry_of_a_package(self):
        r = subprocess.run([sys.executable, "-c", "import sys; sys.argv = ['fivem-forge', 'mcp', '--check']; from fivemforge.entry import main; main()"],
                           cwd=ROOT / "src", capture_output=True, text=True, timeout=120)
        self.assertTrue(json.loads(r.stdout)["ok"], r.stderr)

    def test_publishing_never_starts_by_itself(self):
        text = (ROOT / ".github" / "workflows" / "publish.yml").read_text(encoding="utf-8")
        self.assertEqual(re.search(r"^on:\n((?:  .*\n)+)", text, re.M)[1].split()[0], "workflow_dispatch:")
        self.assertNotRegex(text, r"secrets\.|password|uses: [^@\n]+@(?![0-9a-f]{40})")


if __name__ == "__main__":
    unittest.main()
