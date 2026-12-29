"""What the forge brings to a PC and takes away again: setup, doctor, install, uninstall, clean, and the installer a person starts."""
import ast
import io
import json
import os
import re
import shutil
import subprocess
import sys
import types
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

from support import ROOT, Temp, run

from fivemforge import begin, blend, installing, registry, toolchain, util
from fivemforge.commands import setup
from fivemforge.registry import Component
from fivemforge.util import ForgeError, write_text

WINDOWS = os.name == "nt"


class Parts:
    """Invented components: each is ready once it was installed."""

    def __init__(self, **needs):
        self.made, self.broken = [], set()
        self.table = {n: Component(n, f"what {n} does", lambda n=n: {"ready": n in self.made, "fix": "" if n in self.made else f"fivemforge setup {n}"},
                                   lambda n=n: self.install(n), "7 MB", list(need), n == "main", "") for n, need in needs.items()}

    def install(self, n):
        if n in self.broken:
            raise ForgeError(f"{n} broke", "try again")
        self.made.append(n)


class Home(Temp):
    def setUp(self):
        super().setUp()
        env = mock.patch.dict(os.environ, {"FIVEM_FORGE_HOME": str(self.dir / "home")})
        env.start()
        self.addCleanup(env.stop)

    def parts(self, **needs):
        p = Parts(**needs)
        registry.load()
        for where in (registry, setup):
            patch = mock.patch.object(where, "COMPONENTS", p.table)
            patch.start()
            self.addCleanup(patch.stop)
        return p


class Setup(Home):
    def test_needs_come_first_and_only_once(self):
        p = self.parts(main=["tool"], other=["tool"], tool=[])
        self.assertTrue(setup.bring(["main", "other"])["ok"])
        self.assertEqual(["tool", "main", "other"], p.made)
        self.assertEqual(["ready"] * 3, [d["state"] for d in setup.bring(["main", "other"])["done"]])

    def test_what_a_broken_need_stops_is_said(self):
        p = self.parts(main=["tool"], other=[], tool=[])
        p.broken.add("tool")
        got = setup.bring(["main", "other"])
        self.assertEqual((False, ["other"]), (got["ok"], p.made))
        self.assertIn("needs tool, which failed", next(f["error"] for f in got["failed"] if f["component"] == "main"))
        self.assertEqual("fivemforge setup tool main", got["next"])

    def test_no_room(self):
        self.parts(main=[])
        with mock.patch.object(setup.shutil, "disk_usage", return_value=types.SimpleNamespace(free=20 << 20)), self.assertRaisesRegex(ForgeError, "28 are needed"):
            setup.bring(["main"])

    def test_packs_grow_and_say_what_they_download(self):
        registry.load()
        small, middle, all_ = (set(setup.pack(n)) for n in setup.PACKS)
        self.assertTrue(small < middle < all_)
        self.assertEqual(all_, set(registry.COMPONENTS))
        self.assertTrue(set(setup.ASSETS) <= all_)
        nothing = setup.packs({n: {"ready": False} for n in registry.COMPONENTS})
        self.assertGreater(nothing["scripts"]["download_mb"], 100, "the compiler counts too")
        for c in registry.COMPONENTS.values():
            self.assertGreater(setup.megabytes(c.size), 0, c.id)

    def test_wrong_names(self):
        self.assertIn("packs: scripts, assets, everything", run("setup", "blendr", code=2)["fix"])


class Toolchain(Home):
    def test_every_download_has_a_checksum(self):
        """download() without one would take whatever a broken mirror sends."""
        lost = []
        for f in (ROOT / "src/fivemforge").rglob("*.py"):
            for node in ast.walk(ast.parse(f.read_text(encoding="utf-8"))):
                if isinstance(node, ast.Call) and getattr(node.func, "id", "") == "download" and len(node.args) < 3 and not any(k.arg == "sha" for k in node.keywords) \
                        and f.name != "net.py":     # github_tar compares what came out with checksums.json
                    lost.append(f"{f.name}:{node.lineno}")
        self.assertEqual([], lost)
        from fivemforge.server import artifacts
        for pins in (*artifacts.PINS.values(), *toolchain.PINS.values()):
            for system, pin in pins.items():
                if isinstance(pin, tuple):
                    self.assertRegex(pin[1] or "", r"^(sha512:[0-9a-f]{128}|[0-9a-f]{64})$", system)

    def test_a_compiler_that_cannot_compile_is_passed_over(self):
        """An LLVM without the headers of Visual Studio is on the PATH as well; it was taken, and the build failed after the downloads."""
        good = shutil.which("python")
        with mock.patch.object(toolchain, "which", lambda n: good if n in ("clang", "clang++") else None), mock.patch.object(toolchain, "_makes", return_value=False) as makes:
            self.assertEqual([], toolchain.compilers())
            self.assertEqual("fivemforge setup zig", toolchain.compiler_probe()["fix"])
            self.assertEqual(1, makes.call_count, "asked once, then remembered")
        with mock.patch.object(toolchain, "which", lambda n: good if n in ("clang", "clang++") else None), mock.patch.object(toolchain, "_makes", return_value=True), \
                mock.patch.object(toolchain.time, "time", return_value=4e9):
            self.assertEqual("clang++", toolchain.compiler_probe()["version"], "an hour later it is asked again")

    def test_dotnet_of_a_player_is_no_sdk(self):
        with mock.patch.object(toolchain, "which", return_value=sys.executable), mock.patch.object(toolchain, "run_proc", return_value={"stdout": ""}) as asked:
            self.assertIsNone(toolchain.sdk())
            asked.return_value = {"stdout": "8.0.428 [x]\n11.0.101 [x]\n"}
            self.assertEqual((sys.executable, 11), toolchain.sdk())

    def test_another_blender_is_noticed(self):
        """The add-on belongs to one Blender; after an update of the program everything seemed ready and the first job failed."""
        exe = self.dir / "blender.exe"
        exe.write_bytes(b"one")
        with mock.patch.object(blend, "which", return_value=str(exe)):
            self.assertFalse(blend.probe()["ready"])
            write_text(blend.profile() / "forge-ready", f"Blender 5.3.1, Sollumz {blend.SOLLUMZ[2]}\n{blend._program(str(exe))}")
            self.assertNotIn("fix", blend.probe())
            exe.write_bytes(b"another")
            self.assertEqual("fivemforge setup blender", blend.probe()["fix"])


class Doctor(Home):
    def ask(self, fix=False, full=False):
        return setup.doctor(types.SimpleNamespace(fix=fix, full=full))

    def setUp(self):
        super().setUp()
        for name, value in (("launcher_target", None), ("skills", [])):
            patch = mock.patch.object(installing, name, return_value=value)
            patch.start()
            self.addCleanup(patch.stop)

    def test_an_empty_pc_is_sent_to_setup_and_fix_does_it(self):
        p = self.parts(main=["tool"], extra=[], tool=[])
        got = self.ask()
        self.assertEqual((True, "fivemforge setup", ["main", "extra", "tool"]), (got["ok"], got["next"], list(got["not_set_up"])))
        self.assertIn("about 14 MB", got["warnings"][0]["what"])
        got = self.ask(fix=True)
        self.assertEqual((["tool", "main"], [], 1), (p.made, got["warnings"], len(got["fixed"])))
        self.assertEqual(["extra"], list(got["not_set_up"]), "for other work, and no fault")

    def test_full_says_how_a_host_starts_the_mcp_server(self):
        self.parts()
        host = self.ask(full=True)["mcp"]["mcpServers"]["fivemforge"]
        r = subprocess.run([host["command"], *host["args"], "--version"], capture_output=True, text=True, timeout=60)
        self.assertRegex(r.stdout, r"^\d+\.\d+\.\d+$")

    def test_a_repair_that_fails_is_said(self):
        p = self.parts(main=[])
        p.broken.add("main")
        got = self.ask(fix=True)
        self.assertEqual([], got["fixed"])
        self.assertIn("main broke", got["warnings"][0]["what"])

    def test_a_component_that_crashes_does_not_take_doctor_down(self):
        p = self.parts(main=[])
        p.table["main"].probe = lambda: 1 / 0
        got = self.ask()
        self.assertFalse(got["ok"])
        self.assertIn("ZeroDivisionError", got["problems"][0]["what"])

    def test_a_tool_that_is_gone(self):
        self.parts()
        run("config", "tools.blender=" + str(self.dir / "gone.exe"), code=0)
        self.assertIn("the configured blender is gone", self.ask()["warnings"][0]["what"])
        self.assertEqual(1, len(self.ask(fix=True)["fixed"]))
        self.assertEqual([], self.ask()["warnings"])

    def test_a_launcher_of_a_folder_that_is_gone(self):
        self.parts()
        with mock.patch.object(installing, "launcher_target", return_value=self.dir / "moved away"), mock.patch.object(installing, "install") as install:
            self.assertEqual("fivemforge doctor --fix", self.ask()["next"])
            self.ask(fix=True)
            install.assert_called_once()
        with mock.patch.object(installing, "launcher_target", return_value=self.dir), mock.patch.object(installing, "skills", return_value=[{"state": "differs"}]):
            (self.dir / "fivemforge").write_text("")
            self.assertEqual([], self.ask()["warnings"], "the launcher of another copy is not this one's to change")


class Install(Temp):
    def test_the_user_path_keeps_its_variables(self):
        r"""%USERPROFILE%\bin stays as it is, and the kind of the value too: PowerShell wrote the expanded text back."""
        store = {"Path": (r"%USERPROFILE%\bin;C:\Tools;;", 2)}
        fake = types.SimpleNamespace(HKEY_CURRENT_USER=1, KEY_READ=1, KEY_WRITE=2, REG_EXPAND_SZ=2, CreateKeyEx=lambda *a: mock.MagicMock(),
                                     QueryValueEx=lambda key, name: store[name] if name in store else exec("raise FileNotFoundError"),
                                     SetValueEx=lambda key, name, _, kind, text: store.update({name: (text, kind)}))
        with mock.patch.dict(sys.modules, winreg=fake), mock.patch.object(installing, "_tell_windows") as tell, mock.patch.object(installing, "WINDOWS", True), \
                mock.patch.dict(os.environ, {"LOCALAPPDATA": str(self.dir), "PATH": ""}):
            self.assertFalse(installing.on_the_path())
            tell.assert_not_called()
            installing._user_path(lambda folders: [*folders, str(installing.bin_dir())])
            self.assertEqual((rf"%USERPROFILE%\bin;C:\Tools;{installing.bin_dir()}", 2), store["Path"])
            self.assertTrue(installing.on_the_path())
            self.assertIn("PATH entry", installing.uninstall(skill=False)["removed"])
            self.assertEqual((r"%USERPROFILE%\bin;C:\Tools", 2), store["Path"])

    def test_a_changed_skill_is_kept_aside(self):
        with mock.patch.object(installing.tempfile, "gettempdir", return_value=str(self.dir / "aside")):
            (self.dir / "aside").mkdir()
            copy = Path(installing.put_skill(self.dir))
            installing.put_skill(self.dir)
            self.assertEqual([], list((self.dir / "aside").iterdir()), "the same one needs no backup")
            (copy / "SKILL.md").write_text("mine", encoding="utf-8")
            installing.put_skill(self.dir)
        self.assertEqual("mine", next((self.dir / "aside").glob("*/SKILL.md")).read_text(encoding="utf-8"))
        self.assertNotEqual("mine", (copy / "SKILL.md").read_text(encoding="utf-8"))

    def test_uninstall_keeps_a_changed_skill_aside(self):
        (self.dir / "aside").mkdir()
        same, changed = (self.dir / a / "skills" for a in (".one", ".two"))
        with mock.patch.object(installing.tempfile, "gettempdir", return_value=str(self.dir / "aside")), \
                mock.patch.object(installing, "agent_folders", return_value=[same, changed]), mock.patch.object(installing, "bin_dir", return_value=self.dir / "bin"):
            installing.put_skill(same)
            (Path(installing.put_skill(changed)) / "SKILL.md").write_text("mine", encoding="utf-8")
            got = installing.uninstall(path=False)
        self.assertEqual([], [*same.iterdir(), *changed.iterdir()])
        self.assertEqual(["mine"], [(Path(k) / "SKILL.md").read_text(encoding="utf-8") for k in got["changed_copies_of_the_skill"]])

    def test_the_launcher_names_its_folder(self):
        folder = self.dir / "it's here ü"
        with mock.patch.object(installing, "ROOT", folder), mock.patch.object(installing, "bin_dir", return_value=self.dir):
            self.assertIsNone(installing.launcher_target())
            for file, data in installing.launchers().items():
                file.write_bytes(data)
            self.assertEqual(folder, installing.launcher_target())

    def test_a_plugin_keeps_nothing_in_its_folder(self):
        """An agent deletes the folder of the old version: tools of a gigabyte would be fetched again with every update."""
        root = self.dir / "plugins" / "cache" / "shop" / "fivem-forge" / "2.0.0"
        env = {k: v for k, v in os.environ.items() if k != "FIVEM_FORGE_HOME"} | {"LOCALAPPDATA": str(self.dir / "local"), "XDG_DATA_HOME": str(self.dir / "local")}
        with mock.patch.dict(os.environ, env, clear=True), mock.patch.object(util, "is_checkout", return_value=True):
            for where, inside in ((root, False), (self.dir / "FiveM-Forge", True), (self.dir / "plugins" / "forge", True)):
                with mock.patch.object(util, "ROOT", where):
                    self.assertEqual(inside, util.home().is_relative_to(where), where)
        with mock.patch.object(installing, "is_plugin", return_value=True), self.assertRaisesRegex(ForgeError, "plugin of an AI agent"):
            installing.install()

    def test_the_command_of_the_plugin(self):
        """bin/ is on the PATH of the agent; it starts the forge above it from any folder."""
        sh = shutil.which("sh")
        calls = [[os.environ.get("COMSPEC", "cmd.exe"), "/c", str(ROOT / "bin/fivemforge.cmd")]] if os.name == "nt" else []
        for call in calls + ([[sh, (ROOT / "bin/fivemforge").as_posix()]] if sh else []):
            r = subprocess.run([*call, "--version"], cwd=self.dir, capture_output=True, text=True, timeout=60)
            self.assertRegex(r.stdout, r"^\d+\.\d+\.\d+\S*\s*$", r.stderr)
        self.assertEqual("./", json.loads((ROOT / ".claude-plugin/marketplace.json").read_text(encoding="utf-8"))["plugins"][0]["source"])

    def test_without_python_the_launcher_says_how_to_get_it(self):
        """The copy has no Python of its own and the PATH holds none."""
        for name in ("fivemforge", "fivemforge.cmd"):
            shutil.copy2(ROOT / name, self.dir)
        if os.name == "nt":
            windows, shell = os.environ.get("SystemRoot", "C:\\Windows"), os.environ.get("COMSPEC", "cmd.exe")
            env = {"SystemRoot": windows, "COMSPEC": shell, "PATH": f"{windows}\\System32", "PATHEXT": ".COM;.EXE;.BAT;.CMD"}
            call = [shell, "/c", str(self.dir / "fivemforge.cmd"), "plan", "x"]
        else:
            env, call = {"PATH": str(self.dir / "bin")}, [shutil.which("sh"), str(self.dir / "fivemforge"), "plan", "x"]
            (self.dir / "bin").mkdir()
            (self.dir / "bin/dirname").symlink_to(shutil.which("dirname"))
        r = subprocess.run(call, env=env, cwd=self.dir, capture_output=True, text=True, timeout=60)
        got = json.loads(r.stdout)
        self.assertEqual((2, 2, False), (r.returncode, got["exit"], got["ok"]), r.stderr)
        self.assertIn("Python 3.12", got["error"])
        self.assertTrue(got["next"])

    def test_begin_asks_one_question(self):
        packs = {n: {"for": f"for {n}", "download_mb": mb} for n, mb in (("scripts", 0), ("assets", 940), ("everything", 1500))}
        for typed, want in (([""], "scripts"), (["2"], "assets"), (["yes", "3."], "everything"), (["0"], ""), (["x"] * 9, "scripts"), (EOFError, "scripts")):
            out = io.StringIO()
            with redirect_stdout(out), mock.patch("builtins.input", side_effect=typed):
                self.assertEqual(want, begin.question(packs), typed)
            self.assertIn("940 MB", out.getvalue())
            self.assertIn("1.5 GB", out.getvalue())

    @unittest.skipUnless(WINDOWS and shutil.which("powershell.exe"), "Windows PowerShell 5.1")
    def test_a_pc_without_python(self):
        """The python.exe of Windows itself only opens the Store. It counts as none, and the installer says what it would bring."""
        store = self.dir / "WindowsApps"
        store.mkdir()
        (store / "python.cmd").write_text("@echo Python was not found; run without arguments to install from the Microsoft Store\r\n@exit /b 9009\r\n")
        system = os.environ["SystemRoot"]
        env = {k: v for k, v in os.environ.items() if k.upper() not in ("PSMODULEPATH", "PATH", "LOCALAPPDATA", "PROGRAMFILES")}
        env.update(PATH=f"{store};{system}\\System32;{system}\\System32\\WindowsPowerShell\\v1.0", LOCALAPPDATA=str(self.dir), ProgramFiles=str(self.dir))
        for name in ("Install.ps1", "START-HERE.bat"):
            shutil.copy2(ROOT / name, self.dir)
        ps = ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(self.dir / "Install.ps1"), "-DryRun"]
        r = subprocess.run(ps, capture_output=True, text=True, errors="replace", timeout=120, env=env, cwd=self.dir)
        self.assertIn("Unpack the whole zip", " ".join((r.stdout + r.stderr).split()))
        (self.dir / "src").mkdir()
        (self.dir / "src/start.py").write_text("")
        r = subprocess.run(ps, capture_output=True, text=True, errors="replace", timeout=120, env=env, cwd=self.dir)
        self.assertEqual(0, r.returncode, r.stdout + r.stderr)
        self.assertRegex(r.stdout, r"nothing will be changed\. This PC has no Python 3\.12 or newer: Python [\d.]+ \(16 MB\)")
        self.assertFalse((self.dir / ".forge").exists())
        (self.dir / "Install.ps1").unlink()
        r = subprocess.run(["cmd.exe", "/d", "/c", str(self.dir / "START-HERE.bat")], capture_output=True, text=True, errors="replace", timeout=60, env=env,
                           cwd=self.dir, stdin=subprocess.DEVNULL)
        self.assertEqual(2, r.returncode)
        self.assertIn("Extract All", r.stdout)

    def test_an_old_python_says_so(self):
        text = (ROOT / "src/start.py").read_text(encoding="utf-8")
        ast.parse(text, feature_version=(3, 4))
        out = io.StringIO()
        with redirect_stdout(out), mock.patch.object(sys, "version_info", (3, 9, 6)), mock.patch.dict(os.environ, PATH=""), self.assertRaises(SystemExit) as end:
            exec(compile(text, "start.py", "exec"), {"__name__": "__main__"})
        self.assertEqual(2, end.exception.code)
        self.assertRegex(out.getvalue(), r'^\{"ok": false, "error": "Python 3\.9 is too old".*\}\n$')


class Clean(Home):
    def test_it_only_takes_what_comes_back(self):
        home = self.dir / "home"
        for name in ("cache/big.zip", "tools/sim/run.exe", "servers/mine/server.cfg", "config.json", "somewhere/keep.txt"):
            write_text(home / name, "x" * 2_000_000 if name.endswith("zip") else "x")
        got = run("clean", code=0)
        self.assertEqual((2, ["config.json", "servers", "somewhere"]), (got["can_go"]["cache"]["mb"], got["stays"]))
        self.assertTrue((home / "cache/big.zip").is_file())
        self.assertEqual("fivemforge clean everything --yes", run("clean", "everything", code=0)["next"])
        if WINDOWS:
            subprocess.run(["cmd", "/c", "mklink", "/J", str(home / "cache/link"), str(home / "somewhere")], check=True, capture_output=True)
        else:
            (home / "cache/link").symlink_to(home / "somewhere")
        self.assertTrue(run("clean", "everything", "--yes", code=0)["ok"])
        self.assertEqual(["config.json", "servers", "somewhere"], sorted(p.name for p in home.iterdir()))
        self.assertTrue((home / "somewhere/keep.txt").is_file(), "a link goes, not what it points to")


class Words(unittest.TestCase):
    def test_no_installer_says_what_is_not_so(self):
        """The version of Python the installer brings is one the package accepts, and its address names it."""
        text = (ROOT / "Install.ps1").read_text(encoding="utf-8")
        version = re.search(r"\$pyVersion = '3\.(\d+)\.\d+'", text)
        self.assertGreaterEqual(int(version[1]), 12)
        self.assertRegex(text, r"\$pySha = '[0-9a-f]{64}'")


if __name__ == "__main__":
    unittest.main()
