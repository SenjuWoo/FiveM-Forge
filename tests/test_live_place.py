"""Development-only scene editing, authenticated round trips and portable files."""
import json
import shutil
from pathlib import Path
from unittest.mock import patch

from support import FIXTURES, Temp, needs, run

from fivemforge.server import live


class Placement(Temp):
    def setUp(self):
        super().setUp()
        self.row = {"kind": "prop", "model": "prop_roadcone02a", "at": [1, 2, 3], "rot": [0, 0, 90]}
        self.call = self.enter_patch(patch.object(live, "call", return_value={"items": [self.row]}))
        self.enter_patch(patch("fivemforge.commands.serving.locate_server", return_value=self.dir))

    def enter_patch(self, p):
        self.addCleanup(p.stop)
        return p.start()

    def test_export_replay(self):
        path = self.dir / "scene 1.json"
        reply = run("live", "place", "list", "--out", path, code=0)
        self.assertIn("vector3(1.0, 2.0, 3.0)", reply["lua"])
        self.assertEqual(json.loads(path.read_text())["items"], [self.row])
        run("live", "place", "load", path, "--player", "2", code=0)
        self.call.assert_called_with(self.dir, "place", {"player": 2, "mode": "load", "items": [self.row], "more": False, "last": True})
        run("live", "place", "list", "--out", path, code=2)
        self.assertEqual(self.call.call_count, 2)

    def test_numeric(self):
        run("live", "place", "prop_roadcone02a", "--at", "1", "2", "3", "--heading", "90", code=0)
        self.call.assert_called_once_with(self.dir, "place", {"player": None, "mode": "start", **{k: v for k, v in self.row.items() if k != "kind"}})
        run("live", "place", "set", "--rot", "-30", "0", "12.5", code=0)
        self.assertEqual(self.call.call_args.args[-1]["rot"], [-30, 0, 12.5])
        run("live", "place", "edit", "1", code=0)
        self.assertEqual(self.call.call_args.args[-1]["index"], 1)

    def test_invalid_never_sent(self):
        for args in [("set",), ("load",), ("edit", "0"), ("status", "--player", "0"), ("--model", "cone"), ("edit", "NaN"), ("new", "extra"), ("bad/model",), ("clear", "--heading", "9"),
                     ("prop", "--at", "nan", "0", "1"), ("set", "--rot", "1", "2", "3", "--heading", "4")]:
            run("live", "place", *args, code=2)
        file = self.dir / "bad.json"
        for rows in [[], [self.row] * 201, [None], [dict(self.row, at=[True, 0, 0])], [dict(self.row, rot=[1e99, 0, 0])], [dict(self.row, kind="house")], [dict(self.row, name="x' }")]]:
            file.write_text(json.dumps({"format": "forge-place-v1", "items": rows}))
            run("live", "place", "load", file, code=2)
        self.call.assert_not_called()

    def test_small_reply(self):
        self.call.return_value = {"items": [self.row] * 32}
        result = run("live", "place", code=0)
        self.assertLess(len(json.dumps(result)), 8000)
        self.assertEqual(result["total"], 32)


    def test_a_long_list_goes_in_parts(self):
        file = self.dir / "long.json"
        file.write_text(json.dumps({"format": "forge-place-v1", "items": [self.row] * 90}))
        run("live", "place", "load", file, code=0)
        self.assertEqual([(40, False, False), (40, True, False), (10, True, True)],
                         [(len(c.args[2]["items"]), c.args[2]["more"], c.args[2]["last"]) for c in self.call.call_args_list])

    def test_shapes_without_a_model(self):
        run("live", "place", "zone", "till", "--size", "4", "2", "2", "--heading", "90", code=0)
        self.assertEqual({"player": None, "mode": "start", "kind": "zone", "name": "till", "size": [4, 2, 2], "rot": [0, 0, 90]}, self.call.call_args.args[-1])
        run("live", "place", "sphere", code=0)
        self.assertEqual([2.0], self.call.call_args.args[-1]["size"])
        self.call.reset_mock()
        for args in (("spot", "--size", "1"), ("zone", "--size", "1"), ("zone", "a'b"), ("hide", "prop_bin_01a"), ("apply",), ("list", "--to", "x.lua"), ("remove", "0")):
            run("live", "place", *args, code=2)
        self.call.assert_not_called()

    def test_an_event_with_values_nobody_expects(self):
        self.call.side_effect = lambda folder, op, args: {"lines": ["SCRIPT ERROR: @shop/server.lua:3: attempt to compare"] if args["calls"][0].get("2") == {"$": "nan"} else []}
        d = run("live", "event", "shop:buy", "--args", '["bread", 1]', "--hostile", code=1)
        self.assertEqual(["value 2: not a number"], [x["sent"] for x in d["script_errors"]])
        self.assertEqual({"n": 2, "1": "bread"}, next(c.args[2]["calls"][0] for c in self.call.call_args_list if c.args[2]["calls"][0] == {"n": 2, "1": "bread"}))
        self.assertTrue(run("live", "event", "shop:buy", code=0)["ok"])
        run("live", "event", "shop:buy", "--args", "{", code=2)
        run("live", "event", code=2)


class Apply(Temp):
    CONFIG = "Config = {}\r\nConfig.Props = {\r\n    -- forge:begin props\r\n    { model = 'old' },\r\n    -- forge:end\r\n}\r\nConfig.Price = 5 -- mine\r\n"

    def setUp(self):
        super().setUp()
        self.write("s/server.cfg", 'endpoint_add_tcp "127.0.0.1:30120"\nendpoint_add_udp "127.0.0.1:30120"\nsv_maxClients 8\nsv_master1 ""\n')
        self.rows = [{"kind": "prop", "model": "prop_roadcone02a", "at": [1720, 3290, 41.12345], "rot": [0, 0, 90]},
                     {"kind": "zone", "name": "till", "at": [1, 2, 3], "rot": [0, 0, -90], "size": [2, 2, 2]},
                     {"kind": "hide", "model": "prop_bin_01a", "at": [1722.4, 3287.6, 41.1], "rot": [0, 0, 0]}]
        self.keep("placed-0a", self.rows)

    def keep(self, name, rows):
        self.write(f"s/resources/[dev]/forge-live/{name}.json", json.dumps({"format": "forge-place-v1", "items": rows}))

    def go(self, *words, code=0):
        return run("live", "place", "apply", *words, "--server", self.dir / "s", code=code)

    def test_only_what_stands_between_the_marks(self):
        config = self.dir / "config.lua"
        config.write_bytes(self.CONFIG.encode())
        self.go("--to", config, "--dry-run")
        self.assertEqual(self.CONFIG.encode(), config.read_bytes())
        self.assertEqual("props", self.go("--to", config)["block"])
        new = config.read_bytes().decode()
        self.assertIn("    { kind = 'prop', model = 'prop_roadcone02a', coords = vector3(1720.0, 3290.0, 41.1234), rotation = vector3(0.0, 0.0, 90.0) },\r\n", new)
        self.assertIn("{ kind = 'zone', name = 'till', coords = vector3(1.0, 2.0, 3.0), size = vector3(2.0, 2.0, 2.0), rotation = 270.0 },", new)
        self.assertNotIn("old", new)
        self.assertTrue(new.startswith(self.CONFIG[:45]) and new.endswith("    -- forge:end\r\n}\r\nConfig.Price = 5 -- mine\r\n"))
        self.assertIn("stands there already", self.go("--to", config)["changed"])
        self.assertEqual(1, self.go("--to", config, "--kind", "zone")["rows"])
        self.assertIn("    { name = 'till', coords", config.read_bytes().decode())      # all of one kind need no word for it
        self.go("--to", config, "--kind", "spot", code=2)

    def test_a_file_that_is_not_ready_for_it_stays_as_it_was(self):
        for text, says in (("Config = {}\n", "no place"), ("-- forge:begin props\n-- forge:end\n", "not be valid Lua"), ("x = {\n-- forge:begin props\n}\n", "no end"),
                           ("x = {\n-- forge:begin a\n-- forge:end\n-- forge:begin a\n-- forge:end\n}\n", "2 blocks")):
            with self.subTest(says):
                self.write("config.lua", text)
                self.assertIn(says, self.go("--to", self.dir / "config.lua", *(["--name", "a"] if "2" in says else []), code=2)["error"])
                self.assertEqual(text, (self.dir / "config.lua").read_text())

    def test_a_new_file(self):
        self.assertIn("Placed.props", self.go("--to", self.dir / "props.lua", "--name", "props")["new_file"])
        self.keep("placed-0a", self.rows[:1])
        self.assertEqual(1, self.go("--to", self.dir / "props.lua")["rows"])
        self.assertNotIn("till", (self.dir / "props.lua").read_text())

    @needs("rage", "texconv")
    def test_a_map_imports_the_list_and_keeps_its_own_lines(self):
        run("new", "map", "market", "--in", self.dir, code=0)
        spec = self.dir / "market/map.json"
        old = spec.read_text(encoding="utf-8")
        d = self.go("--to", spec)
        self.assertIn("zone", d["left_out"])
        new = json.loads(spec.read_text(encoding="utf-8"))
        self.assertEqual((["placed.place.json"], "prop_bin_01a"), (new["import"], new["remove"][0]["model"]))
        self.assertTrue(set(old.splitlines()[2:]) <= set(spec.read_text(encoding="utf-8").splitlines()))
        self.assertEqual("nothing: it stands there already", self.go("--to", spec)["changed"])
        built = run("map", "build", spec, "--out", self.dir / "market", code=0)
        self.assertEqual(json.loads(old)["objects"].__len__() + 2, built["entities"])     # its lamp and the cone
        self.keep("placed-0a", self.rows[1:])
        self.go("--to", spec)
        self.assertNotIn("placed.place.json", json.loads(spec.read_text(encoding="utf-8"))["import"])

    def test_which_list(self):
        self.keep("placed-0b", self.rows)
        self.keep("placed-0a.before", self.rows)
        self.assertIn("2 players", self.go("--to", self.dir / "x.lua", code=2)["error"])
        self.go(self.dir / "s/resources/[dev]/forge-live/placed-0b.json", "--to", self.dir / "x.lua")
        self.go("--to", self.dir / "x.txt", code=2)

    def test_the_companion_never_throws_a_list_away(self):
        folder = self.dir / "s/resources/[dev]/forge-live"
        (folder / ".forge-dev-only").write_text("")
        run("live", "install", self.dir / "s", code=0)
        self.assertTrue((folder / "placed-0a.json").is_file())
        kept = run("live", "remove", self.dir / "s", code=0)["kept"]
        self.assertTrue(kept[0].endswith("placed-0a.json") and Path(kept[0]).is_file())


@needs("sim")
class GameLink(Temp):
    def test_routes(self):
        copy = self.dir / live.NAME
        shutil.copytree(live.SOURCE, copy)
        self.write(f"{live.NAME}/token.txt", "ab12" * 16 + "\n")
        (copy / "tests").mkdir()
        shutil.copy(FIXTURES / "live" / "place_spec.lua", copy / "tests")
        self.assertEqual(run("test", copy, code=0)["passed"], 14)
