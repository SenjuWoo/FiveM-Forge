"""crash: dumps made here byte by byte, with a game log and a client log beside them as FiveM leaves them."""
import os
import struct
import time
import unittest
import zipfile
from pathlib import Path
from unittest import mock

from support import Temp, run

from fivemforge.crash import logs, meaning, minidump
from fivemforge.maps import meta
from fivemforge.util import save_json

WHEN = 1_780_000_000
GAMELOG = """============ SYSTEM INFO ============
Physical Free     : (      9855Mb)
============ MISC INFO ============
Version : 3889.0-dev_ng_Live
Player Position (100.000000;200.000000;30.000000)
Current Vehicle : None
============ POOL INFO ============
Pool, StorageSize, Size, Used, FreeCGameScriptHandler, 00000171F43E0D30, 160, 750, 2
CGameScriptResource, 00000171F43E0E20, 40, 3084, 3084
============ ASSET STORES INFO ============
Store, Size, Used
CutSceneStore, 1400, 678ScaleformStore, 852, 850StreamedScripts, 1200, 1154
============ PACK INFO ============
============ STREAMING INFO ============
Is Out of memory      : No : 0
"""


def dump(module: str = "C:\\x\\FiveM_b3889_GTAProcess.exe", offset: int = 0x16AD887, code: int = 0xC0000005, parameters=(0, 2), more=()) -> bytes:
    """Header, directory, exception, modules, names."""
    modules = [(module, 0x140000000, 0x5000000), *((n, 0x7F0000000000 + i * 0x100000, 0x100000) for i, n in enumerate(more))]
    head, table = 32, 24
    exception = head + table
    names = exception + 168 + 4 + 108 * len(modules)
    rows, text = b"", b""
    for name, base, size in modules:
        rows += struct.pack("<QIIII", base, size, 0, 0, names + len(text)) + bytes(84)
        raw = name.encode("utf-16-le")
        text += struct.pack("<I", len(raw)) + raw + b"\0\0"
    record = struct.pack("<IIIIQQII", 7, 0, code, 0, 0, 0x140000000 + offset, len(parameters), 0) + struct.pack(f"<{len(parameters)}Q", *parameters)
    return (struct.pack("<4sIIIIIQ", b"MDMP", 0xA793, 2, head, 0, WHEN, 0) + struct.pack("<III", 6, 168, exception) + struct.pack("<III", 4, 0, exception + 168)
            + record.ljust(168, b"\0") + struct.pack("<I", len(modules)) + rows + text)


class Crash(Temp):
    def setUp(self):
        super().setUp()
        self.client = self.dir / "FiveM/FiveM.app"
        (self.client / "crashes").mkdir(parents=True)
        (self.client / "logs").mkdir()
        patcher = mock.patch.dict(os.environ, {"LOCALAPPDATA": str(self.dir)})
        patcher.start()
        self.addCleanup(patcher.stop)

    def fell(self, name: str = "a.dmp", gamelog: str = GAMELOG, **kw) -> Path:
        p = self.client / "crashes" / name
        p.write_bytes(dump(**kw))
        if gamelog:
            p.with_name(name + ".gamelog").write_text(gamelog, encoding="utf-8")
        return p

    def said(self, *rows: tuple[float, str], ago: float = 60) -> Path:
        """A client log that began `ago` seconds before the crash. rows: (seconds before the crash, text)"""
        p = self.client / "logs" / "CitizenFX_log_2026-05-28T000000.log"
        began = time.strftime("%a %b %d %H:%M:%S %Y", time.localtime(WHEN - ago))
        text = [f"[      1000] [         FiveM]             MainThrd/ --- BEGIN LOGGING AT {began} ---"]
        text += [f"[{int((ago - before) * 1000) + 1000:>10}] [b3889_GTAProce]             MainThrd/ {line}" for before, line in rows]
        p.write_text("\n".join(text) + "\n", encoding="utf-8")
        os.utime(p, (WHEN, WHEN))
        return p

    def test_a_crash_of_the_game(self):
        self.fell()
        self.said((45, "Error loading script @old/client.lua"), (5, "SCRIPT ERROR: @race/client.lua:7: attempt to index a nil value (global 'track')"))
        out = run("crash", code=0)
        self.assertEqual(("crash", "GTA5_b3889.exe+16AD887"), (out["kind"], out["at"]))
        self.assertIn("read something that is not there", out["says"])
        self.assertEqual([100.0, 200.0, 30.0], out["game"]["position"])
        self.assertEqual(["CGameScriptResource: 3084 of 3084", "ScaleformStore: 850 of 852"], out["game"]["nearly_full"])
        self.assertIn("CGameScriptResource", out["suspects"][0]["what"])
        self.assertEqual("the resource race", out["suspects"][1]["what"])
        self.assertEqual(1, len(out["problems"]), "45 seconds before the crash is too early")
        self.assertEqual("fivemforge check race", out["next"])

    def test_fivem_ended_the_game(self):
        for module, kind in (("citizen-devtools.dll", "stopped responding"), ("rage-graphics-five.dll", "graphics error"), ("gta-net-five.dll", "ended itself")):
            self.fell(module=f"C:\\x\\{module}", parameters=(1, 0xDEED))
            out = run("crash", code=0)
            self.assertEqual((kind, f"{module}+16AD887"), (out["kind"], out["at"]))
            self.assertIn("log_missing", out)

    def test_the_pc_of_the_player(self):
        self.fell(module="C:\\Windows\\System32\\nvwgf2umx.dll", more=["C:\\g\\plugins\\shiny.asi"])
        out = run("crash", code=0)
        self.assertIn("one player", out["whose"])
        self.assertEqual("the NVIDIA graphics driver", out["suspects"][0]["what"])
        self.assertIn("shiny.asi", str(out["suspects"]))

    def test_the_same_place_again(self):
        self.fell("a.dmp")
        self.fell("b.dmp")
        self.fell("c.dmp", offset=0x99)
        (self.client / "crashes/empty.dmp").write_bytes(b"")
        self.assertIn("1 of the 2 other", run("crash", self.client / "crashes/a.dmp", code=0)["same_place"])
        self.assertEqual(3, len(run("crash", "--list", code=0)["crashes"]))

    def test_maps_at_the_place(self):
        srv = self.dir / "srv"
        for name, x in (("bar", 100.0), ("far", 900.0)):
            self.write(f"srv/resources/{name}/fxmanifest.lua", "fx_version 'cerulean'\ngame 'gta5'\nthis_is_a_map 'yes'\n")
            m = meta.new("CMapData", name=name, entitiesExtentsMin=(x - 20, 180.0, 0.0), entitiesExtentsMax=(x + 20, 220.0, 60.0),
                         entities=[meta.new("CEntityDef", archetypeName="prop_bench_01a", position=(x + 5, 200.0, 30.0))])
            self.write(f"srv/resources/{name}/stream/{name}.ymap", meta.to_xml(m))
        out = run("crash", self.fell(), "--server", srv, code=0)
        self.assertIn("the map bar", str(out["suspects"]))
        self.assertNotIn("the map far", str(out["suspects"]))

    def test_the_zip_of_the_crash_window(self):
        log = self.said((5, "Error: RAGE error: ERR_STR_INFO_2"))
        path = self.dir / "CfxCrashDump_2026_05_28.zip"
        with zipfile.ZipFile(path, "w") as z:
            z.writestr("1234.dmp", dump())
            z.write(log, "../../CitizenFX_log_2026-05-28T000000.log")
            z.writestr("crashometry.json", '{"crash_hash_key": "harry-nitrogen-rugby", "crashometry_gpu_name": "A card"}')
        out = run("crash", str(path), code=0)
        self.assertEqual("GTA5_b3889.exe+16AD887", out["at"])
        self.assertEqual({"name": "harry-nitrogen-rugby", "card": "A card"}, out["crash"])
        self.assertIn("in the zip", out["log"])
        self.assertIn("ERR_STR_INFO_2", str(out["problems"]))
        self.assertNotIn("forge-crash-", str(out), "the folder it was read in is gone")
        self.assertFalse((self.dir.parent / "CitizenFX_log_2026-05-28T000000.log").exists(), "a name in the zip leads nowhere else")
        empty = self.dir / "other.zip"
        with zipfile.ZipFile(empty, "w") as z:
            z.writestr("a.txt", "x")
        self.assertIn("no crash dump", run("crash", str(empty), code=2)["error"])

    def test_the_clock_of_the_log(self):
        """The client writes when it began in UTC, older ones in the time of the PC"""
        for read in (time.gmtime, time.localtime):
            p = self.said((5, "SCRIPT ERROR: @race/client.lua:7: boom"))
            text = p.read_text(encoding="utf-8")
            here, there = (time.strftime("%a %b %d %H:%M:%S %Y", f(WHEN - 60)) for f in (time.localtime, read))
            p.write_text(text.replace(here, there), encoding="utf-8")
            os.utime(p, (WHEN, WHEN))
            self.assertEqual(p, logs.client_log(p.parent, WHEN))
            self.assertIn("boom", str(logs.last_lines(p, WHEN)))

    def test_a_log_alone(self):
        log = self.said((50, "SCRIPT ERROR: @old/a.lua:1: x"), (3, "MapDataLoadedNode Pool Full, Size == 500"))
        out = run("crash", log, code=0)
        self.assertEqual(1, len(out["problems"]))
        self.assertIn("ymap", out["problems"][0]["means"])
        quiet = self.write("server.log", "Started resource shop\nplayer joined\n")
        self.assertIn("ends without an error", run("crash", quiet, code=0)["note"])

    def test_the_server_program(self):
        self.write("srv/server.cfg", "")
        self.assertIn("server.log", run("crash", self.dir / "srv", code=2)["next"])
        self.write("srv/.fivemforge/server.log", "[    script:shop] SCRIPT ERROR: @shop/server.lua:3: attempt to call a nil value (global 'x')\n")
        save_json(self.dir / "srv/.fivemforge/state.json", {"phase": "ended", "code": 0xC00000FD, "pid": 0})
        with mock.patch("fivemforge.server.process.state", return_value={"running": False, "code": 0xC00000FD}):
            from fivemforge import crash
            out = crash.of_server(self.dir / "srv")
        self.assertEqual("0xC00000FD", out["exit_code"])
        self.assertIn("without an end", out["says"])
        self.assertIn("the resource shop", str(out["suspects"]))

    def test_what_is_no_dump(self):
        self.assertIn("name the file", run("crash", code=2)["fix"])
        for data in (b"MDMP", b"MDMP" + bytes(200)[:28] + b"\xff" * 40, dump()[:90], b"\0\0\0\0rest"):
            p = self.client / "crashes/x.dmp"
            p.write_bytes(data)
            out = run("crash", p, code=2)
            self.assertNotIn("traceback", out, data[:20])
        self.assertIn("crashes", run("crash", "nothing.dmp", code=2)["fix"])


class Meaning(unittest.TestCase):
    def test_every_module_row_says_whose_it_is(self):
        self.assertEqual({"player", "server", "any"}, {r[1] for r in meaning.MODULES})
        self.assertEqual("player", meaning.of_module("dinput8.dll")["side"])
        self.assertEqual({}, meaning.of_module("something.dll"))

    def test_unknown_codes_keep_their_number(self):
        self.assertIn("0x00001234", meaning.kind(0x1234, (), "")[1])

    def test_a_place_outside_of_every_module(self):
        self.assertEqual("", minidump.Dump(0, address=5).place)

    def test_a_game_log_that_is_something_else(self):
        with mock.patch.object(logs, "read_text", return_value="hello"):
            self.assertEqual({}, logs.gamelog(Path("x")))
