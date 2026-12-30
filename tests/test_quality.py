"""The code keeps its own limits (tests/quality.py), and the list of what is above them only gets shorter."""
import json
import re
import shutil
import unittest

import quality

SMALL = {"functions": {"read": [22, 17]}, "files": {"a.py": 900}, "imports": ["a.py -> commands.x"], "rules": {"B007": {"a.py": 2, "b.py": 1}}, "types": {"a.py": 3}}


def changed(**parts) -> dict:
    return {**json.loads(json.dumps(SMALL)), **parts}


class Limits(unittest.TestCase):
    @unittest.skipUnless(shutil.which("ruff"), "ruff is not installed")      # in CI the job `code` looks
    def test_nothing_is_above_the_list(self):
        self.assertEqual([], quality.worse(quality.measure(), json.loads(quality.FILE.read_text(encoding="utf-8"))))

    def test_foreign_code_in_the_workflows_is_pinned(self):
        """A tag of an action can be moved to other code; a commit cannot. The release job writes what everybody downloads."""
        for f in sorted((quality.ROOT / ".github/workflows").glob("*.yml")):
            text = f.read_text(encoding="utf-8")
            for line in re.findall(r"uses: *(.+)", text):
                self.assertRegex(line, r"^(actions|github|pypa)/[\w./-]+@[0-9a-f]{40}  # v\d+\.\d+\.\d+$", f.name)
            self.assertIn("\npermissions:\n  contents: " + ("write" if f.stem == "release" else "read"), text)
            self.assertNotIn("pull_request_target", text)

    def test_what_is_worse_is_named(self):
        self.assertEqual([], quality.worse(SMALL, SMALL))
        for part, value, word in (("functions", {"read": [22, 17, 16]}, "read() branches 16 times, the limit is 15"), ("functions", {"read": [23]}, "the limit is 22"),
                                  ("functions", {"new": [16]}, "new()"), ("files", {"a.py": 901}, "a.py has 901 lines"), ("files", {"new.py": 501}, "the limit is 500"),
                                  ("imports", ["b.py -> commands.x"], "out of commands/"), ("rules", {"B007": {"a.py": 2, "c.py": 2}}, "c.py (2, was 0)"),
                                  ("rules", {"F821": {"a.py": 1}}, "0 are allowed"), ("types", {"a.py": 4}, "pyright: 4 findings")):
            with self.subTest(part=part, value=value):
                got = quality.worse(changed(**{part: value}), SMALL)
                self.assertEqual(1, len(got), got)
                self.assertIn(word, got[0])

    def test_code_may_move(self):
        self.assertEqual([], quality.worse(changed(rules={"B007": {"moved.py": 3}}, types={"moved.py": 3}, functions={"read": [17]}, files={}, imports=[]), SMALL))

    def test_the_list_never_grows(self):
        worse = {"functions": {"read": [30, 16], "new": [40]}, "files": {"a.py": 950, "new.py": 900}, "imports": ["new"], "rules": {"B007": {"a.py": 9}, "F821": {"a.py": 1}},
                 "types": {"a.py": 9}}
        self.assertEqual(changed(functions={"read": [22, 16]}, imports=[]), quality.better(worse, SMALL))
        good = changed(functions={}, files={"a.py": 600}, rules={"B007": {"b.py": 1}}, types={})
        self.assertEqual(good, quality.better(good, SMALL))


if __name__ == "__main__":
    unittest.main()
