"""The agent contract: what AGENTS.md promises about every command, checked on every command."""
import inspect
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
import types
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest import mock

from support import ROOT, Temp, needs, run

import forge_mcp
from fivemforge import calls, guides, util
from fivemforge.registry import COMMANDS, load
from fivemforge.util import read_text, write_text

BRIDGE = ROOT / "forge_mcp.py"
CEILING = 8 * 1024


def cli(*args, cwd=None, home=None, timeout=180):
    env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONPATH=str(ROOT / "src"))
    if home:
        env["FIVEM_FORGE_HOME"] = str(home)
    return subprocess.run([sys.executable, "-m", "fivemforge", *args], cwd=cwd or ROOT, env=env, capture_output=True, text=True, encoding="utf-8",
                          errors="replace", timeout=timeout, stdin=subprocess.DEVNULL)


def commands() -> list[dict]:
    return json.loads(cli("capabilities", "--full").stdout)["commands"]


class OtherNames(Temp):
    def test_a_server_behind_a_link(self):
        """A linked folder, or the short name Windows gives a long one: files found inside have another beginning than the path that was given."""
        real, link = self.dir / "real", self.dir / "link"
        shop = real / "server/resources/[shops]/corner"
        run("new", "shop", "corner", "--out", shop.parent, code=0)
        (real / "server/server.cfg").write_text("ensure corner\n", encoding="utf-8")
        if os.name == "nt":
            import _winapi

            _winapi.CreateJunction(str(real), str(link))
            self.addCleanup(lambda: link.exists() and os.rmdir(link))  # only the link
        else:
            link.symlink_to(real, target_is_directory=True)
        server = link / "server"
        one = server / "resources/[shops]/corner"
        out = self.dir / "out"
        jobs = [("check", server), ("check", one), ("check", one / "server/main.lua"), ("audit", server), ("surface", one), ("survey", server),
                ("survey", server, "--map", out / "map.md"), ("test", one), ("boot", one), ("server", "check", server), ("package", one, "--out", out),
                ("package", server / "resources/[shops]", "--out", out), ("txrecipe", "make", server, "--out", out / "a.yaml"),
                ("txrecipe", "make", "none", "--out", link / "b.yaml"), ("editor", one), ("port", one, "--to", "esx", "--out", out / "ported"),
                ("migrate", one), ("asset", "check", one), ("vehicle", "ids", server / "resources"), ("format", one)]
        with ThreadPoolExecutor(4) as pool:
            for job, r in zip(jobs, pool.map(lambda j: cli(*map(str, j)), jobs)):
                self.assertNotEqual(r.returncode, 3, f"{job}\n{r.stdout[-1500:]}")
        (real / "temp").mkdir()
        with mock.patch.dict(os.environ, dict.fromkeys(("TEMP", "TMP", "TMPDIR"), str(link / "temp"))):
            r = cli("txrecipe", "make", "none", "--out", out / "c.yaml")
        self.assertEqual(r.returncode, 0, r.stdout[-1500:])


class Contract(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.commands = commands()
        cls.names = [c["command"] for c in cls.commands]

    def test_usage_errors_are_one_json_line(self):
        for args, nxt in ((("no-such-command",), "fivemforge capabilities"), (("check", "--nope"), "fivemforge capabilities check"),
                          (("new", "--json", "--nope"), "fivemforge capabilities new")):
            r = cli(*args)
            self.assertEqual((r.returncode, r.stderr), (2, ""), args)
            self.assertEqual(len(r.stdout.strip().splitlines()), 1)
            d = json.loads(r.stdout)
            self.assertFalse(d["ok"])
            self.assertTrue(d["error"] and d["fix"] and d["next"].startswith("fivemforge "), d)
            if args[0] != "no-such-command":
                self.assertEqual(d["next"], nxt)

    def test_a_mistyped_word_names_the_closest_one(self):
        self.assertEqual(json.loads(cli("chek", ".").stdout)["next"], "fivemforge check .")
        self.assertEqual("fivemforge check --edition legacy", json.loads(cli("check", "--editon", "legacy").stdout)["next"])

    def test_a_value_may_start_with_a_minus(self):
        for value in (("--up", "-y"), ("--offset", "-0.1,0,0"), ("--offset", "-.1,0,0")):
            answer = json.loads(cli("weapon", "new", "WEAPON_BAZ", "--like", "no-such-weapon", *value, "--out", "x").stdout)
            self.assertIn("no-such-weapon", answer["error"], value)

    def test_listings_are_bounded(self):
        for args in (("capabilities",), ("doctor",), ("guide",), ("new", "--list"), ("check", "--rules"), ("setup", "--list"), ()):
            r = cli(*args)
            self.assertLess(len(r.stdout.encode()), CEILING, args)
            self.assertEqual(r.stderr, "", args)
            json.loads(r.stdout)
        for ask in ("make me a car", "a whole server with qbox, custom cars, an mlo, new clothes and a drug job with a nice ui", "fix my script"):
            self.assertLess(len(cli("plan", ask).stdout.encode()), 4096, ask)

    def test_every_command_explains_itself(self):
        def one(name):
            r = cli(name, "--help", timeout=60)
            d = json.loads(cli("capabilities", name).stdout)
            return name, r, d
        with ThreadPoolExecutor(6) as pool:
            for name, r, d in pool.map(one, self.names):
                with self.subTest(command=name):
                    self.assertEqual((r.returncode, r.stderr), (0, ""))
                    self.assertEqual({**json.loads(r.stdout), "seconds": 0}, {**d, "seconds": 0}, "--help is the same answer")
                    self.assertTrue(d.get("options") or d.get("takes") or d.get("actions") or name in ("capabilities", "doctor"))
                    self.assertTrue(d["examples"], "an example is the fastest help")
                    self.assertLessEqual(len(d["help"]), 160)
                    self.assertLess(len(json.dumps(d)), CEILING)

    def test_nothing_acts_or_crashes_on_bad_input(self):
        """Every command with nothing, garbage and a missing path: JSON, exit 0 to 2, nothing written."""
        with tempfile.TemporaryDirectory() as td, ThreadPoolExecutor(6) as pool:
            work, home = Path(td) / "work", Path(td) / "home"
            work.mkdir()
            home.mkdir()
            jobs = [(n, extra) for n in self.names if n not in ("setup", "install", "uninstall", "sync") for extra in ((), ("\u0000bad?*name",), ("no/such/path", "--limit", "x"))]
            jobs = [(n, tuple(x.replace("\u0000", "") for x in extra)) for n, extra in jobs]
            for (name, extra), r in zip(jobs, pool.map(lambda j: cli(j[0], *j[1], cwd=work, home=home, timeout=120), jobs)):
                with self.subTest(command=name, args=extra):
                    self.assertIn(r.returncode, (0, 1, 2), r.stdout[-1500:])
                    self.assertEqual(r.stderr, "")
                    json.loads(r.stdout)
            self.assertEqual([p.name for p in work.iterdir()], [])

    def test_where_it_goes_can_be_said_in_two_ways(self):
        with tempfile.TemporaryDirectory(prefix="forge-") as td:
            for option in ("--out", "--in"):
                self.assertEqual(0, cli("new", "script", f"my{option.strip('-')}", option, td, "--set", "framework=standalone").returncode)
                self.assertEqual(0, cli("package", f"{td}/my{option.strip('-')}", option, f"{td}/dist").returncode)
            self.assertEqual({"myin", "myout", "dist"}, {p.name for p in Path(td).iterdir()})

    def test_version_is_bare(self):
        r = cli("--version")
        self.assertRegex(r.stdout, r"^\d+\.\d+\.\d+\s*$")

    def test_paths_with_spaces_and_other_alphabets(self):
        with tempfile.TemporaryDirectory(prefix="forge späce ") as td:
            shutil.copytree(ROOT / "tests" / "fixtures" / "shop", Path(td) / "магазин [a]" / "shop")
            r = cli("check", str(Path(td) / "магазин [a]" / "shop"))
            self.assertEqual(r.returncode, 0, r.stdout)

    @unittest.skipUnless(os.name == "nt", "Windows launcher")
    def test_launcher_passes_arguments_and_exit_codes(self):
        cmd = os.environ.get("COMSPEC", "cmd.exe")
        r = subprocess.run([cmd, "/c", str(ROOT / "fivemforge.cmd"), "--version"], capture_output=True, text=True, timeout=60)
        self.assertRegex(r.stdout, r"^\d+\.\d+\.\d+\s*$")
        r = subprocess.run([cmd, "/c", str(ROOT / "fivemforge.cmd"), "nope"], capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 2)

    def test_launchers_never_run_a_file_of_the_folder_they_are_called_in(self):
        """An agent stands in a downloaded resource when it calls the forge; a json.py in there is not the forge's."""
        with tempfile.TemporaryDirectory(prefix="forge test ") as d:
            for name in ("json", "argparse", "fivemforge"):
                (Path(d) / f"{name}.py").write_text(f"raise SystemExit('ran {name}.py of the folder')", encoding="utf-8")
            env = {k: v for k, v in os.environ.items() if k not in ("PYTHONPATH", "PYTHONSAFEPATH")}
            sh = shutil.which("sh")
            calls = [[os.environ.get("COMSPEC", "cmd.exe"), "/c", str(ROOT / "fivemforge.cmd")]]
            if os.name != "nt":
                calls = [[str(ROOT / "fivemforge")]]  # as the README says it: the file has to be executable
            elif sh:
                calls.append([sh, (ROOT / "fivemforge").as_posix()])
            for call in calls:
                with self.subTest(call[0]):
                    r = subprocess.run([*call, "--version"], cwd=d, env=env, capture_output=True, text=True, timeout=60)
                    self.assertRegex(r.stdout, r"^\d+\.\d+\.\d+\s*$", r.stderr)

    def test_programs_of_the_folder_are_never_run(self):
        """Windows looks for a program in the current folder first: a git.bat in a downloaded resource would run."""
        names = ("git", "ffmpeg", "taskkill", "stylua")
        with tempfile.TemporaryDirectory(prefix="forge test ") as d:
            home, folder = Path(d) / "forge", Path(d) / "resource"
            folder.mkdir()
            for name in (*names, "python"):
                f = folder / (name + (".bat" if os.name == "nt" else ""))
                f.write_text("@echo off\necho PLANTED\n" if os.name == "nt" else "#!/bin/sh\necho PLANTED\n", encoding="utf-8")
                f.chmod(0o755)
            env = {k: v for k, v in os.environ.items() if k.upper() not in ("NODEFAULTCURRENTDIRECTORYINEXEPATH", "PYTHONPATH")}
            env["PATH"] = os.pathsep.join([".", "", env["PATH"]])
            code = ("import sys; sys.path.insert(0, sys.argv[1]); from fivemforge.util import ForgeError, run_proc, which\n"
                    f"for n in {names}:\n"
                    "    print('found', which(n))\n"
                    "    try: print(run_proc([n, '--version'])['stdout'])\n"
                    "    except ForgeError: pass\n")
            r = subprocess.run([sys.executable, "-I", "-c", code, str(ROOT / "src")], cwd=folder, env=env, capture_output=True, text=True, timeout=60)
            self.assertEqual(0, r.returncode, r.stderr)
            self.assertNotIn("PLANTED", r.stdout)
            self.assertNotRegex(r.stdout, r"(?m)^found \.")
            if os.name == "nt":  # a copy without .venv: the launcher itself has to find Python
                shutil.copytree(ROOT / "src", home / "src", ignore=shutil.ignore_patterns("__pycache__"))
                shutil.copy2(ROOT / "fivemforge.cmd", home)
                env["PATH"] = os.pathsep.join([str(Path(sys.executable).parent), os.environ["PATH"]])
                r = subprocess.run([os.environ.get("COMSPEC", "cmd.exe"), "/c", str(home / "fivemforge.cmd"), "--version"], cwd=folder, env=env,
                                   capture_output=True, text=True, timeout=60)
                self.assertRegex(r.stdout, r"^\d+\.\d+\.\d+\s*$", r.stderr)

    def test_no_program_is_started_by_its_bare_name(self):
        """run_proc and which leave the current folder out; subprocess with a bare name, shutil.which and python -m do not."""
        bad = []
        for f in (ROOT / "src/fivemforge").rglob("*.py"):
            text = f.read_text(encoding="utf-8")
            bad += [f"{f.name}: {m[0]}" for m in re.finditer(r"""subprocess\.\w+\(\s*\[\s*["'][^"']+|\bshutil\.which\(|sys\.executable, "-m\"""", text)]
        self.assertEqual([], bad)

    @unittest.skipUnless(os.name == "nt", "the launcher of Windows")
    def test_launcher_after_the_installer_made_its_environment(self):
        """Install.ps1 leaves a .venv beside it, which the launcher then prefers. A checkout has none, so this path needs a test of its own."""
        with tempfile.TemporaryDirectory(prefix="forge test ") as d:
            home, elsewhere = Path(d) / "FiveM Forge", Path(d) / "elsewhere"
            (elsewhere / "fivemforge").mkdir(parents=True)  # a folder of the caller must not win
            (elsewhere / "fivemforge/__init__.py").write_text("raise SystemExit('the wrong package')", encoding="utf-8")
            shutil.copytree(ROOT / "src", home / "src", ignore=shutil.ignore_patterns("__pycache__"))
            shutil.copy2(ROOT / "fivemforge.cmd", home)
            subprocess.run([sys.executable, "-m", "venv", "--without-pip", str(home / ".venv")], check=True, timeout=120)
            env = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}
            for bin_ in (home / ".venv", home / "none"):
                if bin_.name == "none":
                    (home / ".venv").rename(bin_)
                r = subprocess.run([os.environ.get("COMSPEC", "cmd.exe"), "/c", str(home / "fivemforge.cmd"), "--version"], cwd=elsewhere, env=env,
                                   capture_output=True, text=True, timeout=60)
                self.assertRegex(r.stdout, r"^\d+\.\d+\.\d+\s*$", r.stderr)


class Documents(unittest.TestCase):
    """What the documents, guides, routes and the forge's own messages tell somebody to type."""

    @staticmethod
    def lines(f: Path) -> list[str]:
        text = f.read_text(encoding="utf-8")
        if f.suffix == ".json":
            found = [m.replace('\\"', '"') for m in re.findall(r'"(?:run|next)": "(fivemforge (?:[^"\\]|\\.)*)"|`(fivemforge [^`]+)`', text) for m in m if m]
        elif f.suffix == ".py":
            found = re.findall(r"`(fivemforge [^`{\n]+)`", text)
        else:
            blocks = "\n".join(re.findall(r"```\w*\n(.*?)```", text, re.S))
            found = re.findall(r"`(fivemforge [^`\n]+)`", text) + re.findall(r"(?m)^\s*(?:\$ )?(fivemforge .+)$", blocks)
        return [re.split(r"\s+(?:#|->|\||&&|;)", x)[0] for x in found]

    def test_every_line_in_the_docs_is_a_call_the_forge_accepts(self):
        """`<name>` stands for a value, [--option] for one that may be left out."""
        load()
        inside = ROOT / "src/fivemforge"
        files = [ROOT / "AGENTS.md", ROOT / "README.md", *(ROOT / "docs").glob("*.md"), *(ROOT / "skills").rglob("*.md"),
                 *(inside / "knowledge").rglob("*.md"), *(inside / "templates").rglob("README.md"), *(inside / "templates").rglob("template.json"),
                 *(inside / "knowledge/intents").glob("*.json"), *(inside / "knowledge/errors").glob("*.json"), *inside.rglob("*.py")]
        seen, wrong = 0, []
        for f in files:
            for line in self.lines(f):
                plain = re.sub(r"\[(-[^\]]*)\]", r"\1", line)
                plain = re.sub(r"<([^<>]*)>", lambda m: re.sub(r"\W+", "_", m[1]) or "x", plain).replace("...", "").replace("\\", "/")
                try:
                    words = [w for w in shlex.split(plain)[1:] if w not in ("--help", "--json")]
                    seen += bool(words)
                    if words and words[0] in COMMANDS:
                        calls.read(COMMANDS[words[0]], words[1:])
                    elif words and re.fullmatch(r"[a-z]+", words[0]) and words[0] not in ("x", "command", "help"):
                        wrong.append(f"{f.relative_to(ROOT).as_posix()}: {line}: no such command")
                except calls.Wrong as e:
                    if e.kind in ("foreign", "unknown", "action"):      # a value left out is how a document writes
                        wrong.append(f"{f.relative_to(ROOT).as_posix()}: {line}: {e}")
                except ValueError:
                    pass    # half a quotation
        self.assertGreater(seen, 1500)
        self.assertEqual([], sorted(set(wrong)))


class Bridge(unittest.TestCase):
    def talk(self, *messages, timeout=240):
        feed = "".join(json.dumps(m) + "\n" for m in messages)
        r = subprocess.run([sys.executable, str(BRIDGE)], input=feed, capture_output=True, text=True, encoding="utf-8", timeout=timeout, cwd=ROOT)
        return {m["id"]: m for m in map(json.loads, r.stdout.splitlines())}

    def call(self, name, **arguments):
        return self.talk({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": name, "arguments": arguments}})[1]["result"]

    def said(self, name, **arguments):
        """(the answer as an object, whether the call failed). It is there once, as text."""
        r = self.call(name, **arguments)
        self.assertNotIn("structuredContent", r, "the same answer twice costs twice")
        return json.loads(r["content"][0]["text"]), r["isError"]

    def test_handshake_and_errors(self):
        got = self.talk({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18", "capabilities": {}}},
                        {"jsonrpc": "2.0", "method": "notifications/initialized"}, {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
                        {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "nope", "arguments": {}}},
                        {"jsonrpc": "2.0", "id": 4, "method": "no/such"})
        self.assertEqual((got[1]["result"]["protocolVersion"], got[1]["result"]["serverInfo"]["name"]), ("2025-06-18", "fivemforge"))
        self.assertEqual([t["name"] for t in got[2]["result"]["tools"]], [f"fivemforge_{k}" for k in ("plan", "capabilities", "doctor", "run", "look")])
        self.assertLess(len(json.dumps(got[2])), 4096, "the tool list is paid for in every turn")
        self.assertIn("error", got[3])
        self.assertEqual(got[4]["error"]["code"], -32601)

    def test_hosts_of_2026_ask_without_a_handshake(self):
        def meta(version):
            return {"_meta": {"io.modelcontextprotocol/protocolVersion": version, "io.modelcontextprotocol/clientCapabilities": {}}}
        got = self.talk({"jsonrpc": "2.0", "id": "a", "method": "server/discover", "params": meta("2026-07-28")},
                        {"jsonrpc": "2.0", "id": "b", "method": "tools/list", "params": meta("2026-07-28")},
                        {"jsonrpc": "2.0", "id": "c", "method": "tools/list", "params": meta("1999-01-01")},
                        {"jsonrpc": "2.0", "id": "d", "method": "initialize", "params": {"protocolVersion": "2026-07-28"}})
        self.assertEqual("2026-07-28", got["a"]["result"]["supportedVersions"][0])
        for one in "ab":
            self.assertEqual(("complete", "public"), (got[one]["result"]["resultType"], got[one]["result"]["cacheScope"]))
        self.assertEqual((-32022, "1999-01-01"), (got["c"]["error"]["code"], got["c"]["error"]["data"]["requested"]))
        self.assertEqual("2025-11-25", got["d"]["result"]["protocolVersion"], "who begins with a handshake gets the newest version that has one")

    def test_findings_are_an_answer_and_a_wrong_call_is_an_error(self):
        d, failed = self.said("fivemforge_run", args=["check", "shop"], cwd=str(ROOT / "tests" / "fixtures"))
        self.assertEqual((False, 1), (failed, d["resources"]))
        with tempfile.TemporaryDirectory() as td:
            (Path(td) / "broken").mkdir()
            (Path(td) / "broken/fxmanifest.lua").write_text("fx_version 'cerulean'\ngame 'gta5'\nclient_script 'a.lua'\n", encoding="utf-8")
            (Path(td) / "broken/a.lua").write_text("local x = = 1\n", encoding="utf-8")
            d, failed = self.said("fivemforge_run", args=["check", td])
            self.assertEqual((False, False), (d["ok"], failed), "a broken resource is what the caller asked about")
        d, failed = self.said("fivemforge_run", args=["chekc", "shop"])
        self.assertTrue(failed)
        self.assertEqual("fivemforge check shop", d["next"])

    def test_a_line_as_one_types_it(self):
        for args in ("fivemforge guide security", ["fivemforge", "guide", "security"], ["guide", "security"]):
            d, failed = self.said("fivemforge_run", args=args)
            self.assertEqual(("security", False), (d["topic"], failed))
        self.assertEqual(["check", r"C:\new folder\shop", "--full"], forge_mcp._words(r'./fivemforge check "C:\new folder\shop" --full'))
        self.assertEqual(["it's"], forge_mcp._words(["it's"]))
        for bad in ([], "", 'check "shop', None, 7):
            self.assertTrue(self.said("fivemforge_run", args=bad)[1], bad)

    def test_a_wish_that_looks_like_an_option(self):
        self.assertFalse(self.said("fivemforge_plan", request="--help me with a taxi job")[1])

    def test_look_returns_an_image(self):
        with tempfile.TemporaryDirectory() as td:
            png = Path(td) / "a.png"
            png.write_bytes(b"\x89PNG\r\n\x1a\n" + b"0" * 20)
            r = self.call("fivemforge_look", path=str(png))
            self.assertEqual((r["content"][1]["type"], r["content"][1]["mimeType"]), ("image", "image/png"))
        self.assertTrue(self.call("fivemforge_look", path=str(ROOT / "README.md"))["isError"])

    def test_check(self):
        r = subprocess.run([sys.executable, str(BRIDGE), "--check"], capture_output=True, text=True, timeout=60)
        self.assertTrue(json.loads(r.stdout)["ok"])


STAND_IN = """import json, subprocess, sys, time
line = sys.stdin.readline()
if not line:
    sys.exit()
args = json.loads(line)["args"]
if args[0] == "die":
    sys.exit(5)
if args[0] == "sleep":
    child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    open(args[1], "w").write(str(child.pid))
    time.sleep(60)
print(json.dumps({"ok": True, "args": args}))
"""


class Warm(Temp):
    """One MCP server over several calls: side by side, cancelled, out of time, with a process that dies."""

    def setUp(self):
        super().setUp()
        self.sent = []
        script = self.write("start.py", STAND_IN)

        def start():
            return subprocess.Popen([sys.executable, str(script)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                    start_new_session=os.name != "nt")
        for name, value in (("_start", start), ("send", self.sent.append), ("PULSE", 0.3)):
            patch = mock.patch.object(forge_mcp, name, value)
            patch.start()
            self.addCleanup(patch.stop)
        self.addCleanup(forge_mcp.SPARE.close)

    def ask(self, mid, args):
        forge_mcp.handle({"jsonrpc": "2.0", "id": mid, "method": "tools/call",
                          "params": {"name": "fivemforge_run", "arguments": {"args": args}, "_meta": {"progressToken": mid}}})

    def until(self, what, seconds=20):
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            if got := what():
                return got
            time.sleep(0.02)
        self.fail("did not happen")

    def answers(self, mid):
        return [m for m in self.sent if m.get("id") == mid]

    def gone(self, pid: int) -> bool:
        if os.name == "nt":
            return str(pid) not in subprocess.run(["tasklist", "/FI", f"PID eq {pid}", "/NH"], capture_output=True, text=True).stdout
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return True
        state = Path(f"/proc/{pid}/stat")
        return state.is_file() and ") Z" in state.read_text()       # dead, and nobody collected it yet

    def test_a_cancelled_call_ends_with_all_it_started_and_says_nothing(self):
        note = self.dir / "pid"
        cancel = {"jsonrpc": "2.0", "method": "notifications/cancelled", "params": {"requestId": "long"}}
        self.ask("long", ["sleep", str(note)])
        self.ask("short", ["hello"])
        self.until(lambda: self.answers("short"))
        self.assertFalse(self.answers("long"), "a long call does not hold up a short one")
        pid = int(self.until(lambda: note.is_file() and note.read_text()))
        pulse = self.until(lambda: [m for m in self.sent if m.get("method") == "notifications/progress"])[0]
        self.assertEqual("long", pulse["params"]["progressToken"])
        forge_mcp.handle(cancel)
        self.until(lambda: not forge_mcp._calls and self.gone(pid))
        self.assertFalse(self.answers("long"))
        forge_mcp.handle(cancel)        # late: the call is not there any more

    def test_time_is_up(self):
        got = forge_mcp.Call().cli(["sleep", str(self.dir / "pid")], timeout=1)
        self.assertIsNone(got["exit"])
        self.assertTrue(forge_mcp.answer(got)[1])
        self.assertIn("stopped after 1 s", got["text"])

    def test_a_process_that_died_is_replaced(self):
        self.ask(1, ["die"])
        self.assertTrue(self.until(lambda: self.answers(1))[0]["result"]["isError"])
        waiting = self.until(lambda: forge_mcp.SPARE.process)
        waiting.kill()
        waiting.communicate()
        self.ask(2, ["hello"])
        self.assertFalse(self.until(lambda: self.answers(2))[0]["result"]["isError"])

    def test_after_an_update_the_old_code_does_not_answer(self):
        forge_mcp.SPARE.refill()
        old = forge_mcp.SPARE.process
        with mock.patch.object(forge_mcp.Spare, "_code", staticmethod(lambda: "new")):
            fresh = forge_mcp.SPARE.take()
        self.assertIsNot(old, fresh)
        old.communicate()
        fresh.communicate()


def shortens(fn, depth: int = 4) -> set[str]:
    """Places a command can reach that cut a list: calls of clip() and fitting(), answers with `not_shown`."""
    todo, seen, hits = [(fn, 0)], set(), set()
    while todo:
        f, level = todo.pop()
        f = inspect.unwrap(f)
        if f in seen or not f.__module__.startswith("fivemforge.") or f.__name__ in ("clip", "fitting"):
            continue
        seen.add(f)
        codes = [f.__code__]
        for code in codes:
            codes += [c for c in code.co_consts if isinstance(c, types.CodeType)]
        names = {n for code in codes for n in code.co_names}
        cut = {n for n in ("clip", "fitting") if getattr(f.__globals__.get(n), "__module__", "") == "fivemforge.util" and n in names}
        if cut or any(c == "not_shown" for code in codes for c in code.co_consts):
            hits.add(f"{f.__module__}.{f.__name__}")
        if level == depth:
            continue
        known = [f.__globals__.get(n) for n in names]
        inside = [getattr(m, n, None) for m in known if isinstance(m, types.ModuleType) and m.__name__.startswith("fivemforge") for n in names]
        tables = [v for t in known if isinstance(t, dict) for v in t.values()]
        todo += [(x, level + 1) for x in (*known, *inside, *tables) if isinstance(x, types.FunctionType)]
    return hits


class WholeAnswers(Temp):
    """AGENTS.md: default answers are short, `--full` or `--limit` shows more."""

    def test_a_command_that_shortens_offers_the_rest(self):
        load()
        found = {name: hits for name, c in COMMANDS.items() if (hits := shortens(c.fn))}
        self.assertLess(15, len(found), "the search finds the commands that are known to shorten")
        silent = {
            name: sorted(hits) for name, hits in found.items() if not {"--full", "--limit"} & {str(n) for x in COMMANDS[name].args for n in x.names}
        }
        self.assertEqual({}, silent, "add --full (or --limit N) and let it reach the list")

    def test_full_reaches_the_list(self):
        plain = [row["match"] for row in guides.errors() if re.fullmatch(r"[\w ':,-]+", row["match"])]
        log = self.write("server.log", "\n".join(plain) + "\n")
        short, full = run("explain", log), run("explain", log, "--full")
        self.assertLess(15, full["matches"])
        self.assertEqual((full["matches"], 15, full["matches"]), (short["matches"], len(short["items"]), len(full["items"])))


class Boot(Temp):
    @needs("sim")
    def test_a_whole_server_fits_into_one_answer(self):
        for i in range(60):
            self.resource(f"resources/res{i:02}", {"server.lua": f"for n = 1, 5 do print('line ' .. n .. ' of a talkative resource, number {i}') end\n"})
        self.resource("resources/broken", {"server.lua": "error('stop here')\n"})
        answer = run("boot", self.dir / "resources", "--players", 0, "--seconds", 1, code=1)
        self.assertLess(len(json.dumps(answer, ensure_ascii=False).encode()), 8192)
        self.assertIn("stop here", json.dumps(answer["errors"]))
        self.assertEqual(answer["not_shown"]["resources"] + len(answer["resources"]), 61)
        everything = run("boot", self.dir / "resources", "--players", 0, "--seconds", 1, "--full", code=1)
        self.assertEqual(len(everything["resources"]), 61)
        self.assertNotIn("not_shown", everything)
        asked = run("boot", self.dir / "resources", "--players", 0, "--seconds", 1, "--log", 200, code=1)
        self.assertEqual(len(asked["log"]), 200, "a number somebody asks for is kept")

    @needs("sim")
    def test_an_answer_that_fits_is_the_same_as_ever(self):
        for name, text in (("zeta", "print('z')\n"), ("alpha", "CreateThread(function() while true do Wait(0) GetGameTimer() end end)\n"), ("mid", "error('stop here')\n")):
            self.resource(f"resources/{name}", {"server.lua": text})
        short, full = (run("boot", self.dir / "resources", "--players", 1, "--seconds", 1, *more, code=1) for more in ((), ("--full",)))
        self.assertEqual({**short, "seconds": 0}, {**full, "seconds": 0}, "same fields, same order of resources")

    @needs("sim")
    def test_a_call_from_code_that_knows_no_full(self):
        """How `port` calls it, and how everybody did before --full existed."""
        from argparse import Namespace

        from fivemforge.commands.testing import boot
        for i in range(60):
            self.resource(f"resources/res{i:02}", {"server.lua": f"for n = 1, 5 do print('line ' .. n .. ' of a talkative resource, number {i}') end\n"})
        out = boot(Namespace(path=str(self.dir / "resources"), framework=None, lib=[], timeout=300, players=0, seconds=1, run=[], log=30))
        self.assertEqual((out["ok"], len(out["resources"]), len(out["log"])), (True, 60, 30))
        self.assertNotIn("not_shown", out)


class SideBySide(Temp):
    """Two agents on one server: a file that one replaces is read by the other."""

    def test_reading_while_another_replaces_the_file(self):
        file = self.dir / "fxmanifest.lua"
        write_text(file, "a" * 5000)
        code = (f"import sys, time\nsys.path.insert(0, {str(ROOT / 'src')!r})\nfrom fivemforge.util import write_text\nend = time.time() + 2.5\n"
                "while time.time() < end:\n    write_text(sys.argv[1], 'b' * 5000)")
        writers = [subprocess.Popen([sys.executable, "-c", code, str(file)]) for _ in range(2)]
        while any(w.poll() is None for w in writers):
            self.assertEqual(len(read_text(file)), 5000)
        self.assertEqual([w.returncode for w in writers], [0, 0])

    def test_a_file_that_stays_locked_is_still_an_error(self):
        with mock.patch.object(util, "_patience", [0.3]):
            with mock.patch.object(Path, "read_bytes", side_effect=PermissionError(13, "locked")) as read, self.assertRaises(PermissionError):
                read_text(self.dir / "x.lua")
            self.assertEqual(util._patience, [0.2])
        self.assertGreater(read.call_count, 1)
        with mock.patch.object(Path, "read_bytes", side_effect=[PermissionError(13, "busy"), b"ok"]):
            self.assertEqual(read_text(self.dir / "x.lua"), "ok")
        with mock.patch.object(Path, "read_bytes", side_effect=FileNotFoundError(2, "gone")) as read, self.assertRaises(FileNotFoundError):
            read_text(self.dir / "x.lua")
        self.assertLessEqual(read.call_count, 3)


if __name__ == "__main__":
    unittest.main()
