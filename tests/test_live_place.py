"""Development-only scene editing, authenticated round trips and portable files."""
import json
import shutil
from unittest.mock import patch

from support import FIXTURES, Temp, needs, run

from fivemforge.server import live


class Placement(Temp):
    def setUp(self):
        super().setUp()
        self.row = {"model": "prop_roadcone02a", "at": [1, 2, 3], "rot": [0, 0, 90]}
        self.call = self.enter_patch(patch.object(live, "call", return_value={"items": [self.row]}))
        self.enter_patch(patch("fivemforge.commands.serving.locate_server", return_value=self.dir))

    def enter_patch(self, p):
        self.addCleanup(p.stop)
        return p.start()

    def test_export_replay(self):
        path = self.dir / "scene 1.json"
        reply = run("live", "place", "list", "--out", path, code=0)
        self.assertIn("vector3(1, 2, 3)", reply["lua"])
        self.assertEqual(json.loads(path.read_text())["items"], [self.row])
        run("live", "place", "load", path, "--player", "2", code=0)
        self.call.assert_called_with(self.dir, "place", {"player": 2, "mode": "load", "items": [self.row]})
        run("live", "place", "list", "--out", path, code=2)
        self.assertEqual(self.call.call_count, 2)

    def test_numeric(self):
        run("live", "place", "prop_roadcone02a", "--at", "1", "2", "3", "--heading", "90", code=0)
        self.call.assert_called_once_with(self.dir, "place", {"player": None, "mode": "start", **self.row})
        run("live", "place", "set", "--rot", "-30", "0", "12.5", code=0)
        self.assertEqual(self.call.call_args.args[-1]["rot"], [-30, 0, 12.5])
        run("live", "place", "edit", "1", code=0)
        self.assertEqual(self.call.call_args.args[-1]["index"], 1)

    def test_invalid_never_sent(self):
        for args in [("set",), ("load",), ("edit", "0"), ("status", "--player", "0"), ("--model", "cone"), ("edit", "NaN"), ("new", "extra"), ("bad/model",), ("clear", "--heading", "9"),
                     ("prop", "--at", "nan", "0", "1"), ("set", "--rot", "1", "2", "3", "--heading", "4")]:
            run("live", "place", *args, code=2)
        file = self.dir / "bad.json"
        for rows in [[], [self.row] * 33, [None], [dict(self.row, at=[True, 0, 0])], [dict(self.row, rot=[1e99, 0, 0])]]:
            file.write_text(json.dumps({"format": "forge-place-v1", "items": rows}))
            run("live", "place", "load", file, code=2)
        self.call.assert_not_called()

    def test_small_reply(self):
        self.call.return_value = {"items": [self.row] * 32}
        result = run("live", "place", code=0)
        self.assertLess(len(json.dumps(result)), 8000)
        self.assertEqual(result["total"], 32)


@needs("sim")
class GameLink(Temp):
    def test_routes(self):
        copy = self.dir / live.NAME
        shutil.copytree(live.SOURCE, copy)
        self.write(f"{live.NAME}/token.txt", "ab12" * 16 + "\n")
        (copy / "tests").mkdir()
        shutil.copy(FIXTURES / "live" / "place_spec.lua", copy / "tests")
        self.assertEqual(run("test", copy, code=0)["passed"], 7)
