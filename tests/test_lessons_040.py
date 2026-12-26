"""Regression tests for the 2026-12-26 lesson-inbox fixes folded into 0.4.0."""
from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from fivemforge.server import logs, push as spush
from support import Temp, needs, run


class ServerLogsLessons(unittest.TestCase):
    def test_er_substring_not_error_and_uppercase_er_is_error(self):
        lines = [
            "[ citizen-server-impl] Started resource river_border_gate",
            "[ citizen-server-impl] Started resource my_broker_office",
            "[ citizen-server-impl] Started resource plain_shop",
            "[    script:oxmysql] ER_DUP_ENTRY: Duplicate entry '1' for key 'PRIMARY'",
        ]
        self.assertEqual(logs.parse(lines[0])["level"], "info")
        self.assertEqual(logs.parse(lines[1])["level"], "info")
        self.assertEqual(logs.parse(lines[3])["level"], "error")
        p = logs.problems(lines, limit=20)
        self.assertEqual(p["verdict"]["started"], 3)
        self.assertEqual(p["errors"], 1)
        self.assertIn("ER_DUP_ENTRY", p["items"][0]["text"])

    def test_entitlement_joined_and_legacy_warning_stays_warning(self):
        lines = [
            "[resources:some_map] Warning: could not find file `a.xml` (defined in fxmanifest.lua:5)",
            "[    c-scripting-core] You lack the required entitlement to use some_script",
            "[ citizen-server-impl] Couldn't start resource some_script.",
            "[    script:myshop] SCRIPT ERROR: @myshop/server.lua:10: boom",
        ]
        self.assertEqual(logs.parse(lines[0])["level"], "warning")
        p = logs.problems(lines, limit=20)
        self.assertEqual(p["warnings"], 1)
        self.assertEqual(p["verdict"]["script_errors"], 1)
        self.assertEqual(len(p["verdict"]["not_started"]), 1)
        self.assertEqual(p["verdict"]["not_started"][0]["resource"], "some_script")
        self.assertIn("entitlement", p["verdict"]["not_started"][0]["reason"].lower())
        # Failed start is ranked ahead of script error and warning
        self.assertIn("some_script", p["items"][0]["text"])
        self.assertEqual(p["items"][-1]["level"], "warning")


class DeployPlanAndPushLessons(Temp):
    def _init_repo(self) -> Path:
        repo = self.dir / "repo"
        repo.mkdir()
        git = shutil.which("git")
        self.assertIsNotNone(git)

        def g(*args):
            r = subprocess.run([git, "-C", str(repo), *args], capture_output=True, text=True, check=True)
            return r.stdout

        def _w(path: Path, text: str) -> None:
            path.write_text(text, encoding="utf-8", newline="\n")

        g("init")
        g("config", "user.email", "t@example.invalid")
        g("config", "user.name", "Test")
        g("config", "core.autocrlf", "false")
        _w(repo / ".fivemforge.json", '{"server_owned": ["*/calibration.json"]}\n')
        res = repo / "resources" / "[local]" / "shop"
        res.mkdir(parents=True)
        _w(res / "fxmanifest.lua", "fx_version 'cerulean'\ngame 'gta5'\nserver_script 'server.lua'\n")
        _w(res / "server.lua", "return 1\n")
        _w(res / "calibration.json", '{"v": 1}\n')
        _w(repo / "PLAN.md", "# plan v1\n")
        g("add", "-A")
        g("commit", "-m", "v1")
        g("tag", "live")

        _w(res / "server.lua", "return 2\n")
        _w(res / "extra.lua", "return 3\n")
        _w(res / "calibration.json", '{"v": 2}\n')
        _w(repo / "PLAN.md", "# plan v2\n")
        (repo / "docs").mkdir()
        _w(repo / "docs" / "note.md", "note\n")
        g("add", "-A")
        g("commit", "-m", "v2")
        return repo

    def test_deploy_plan_excludes_docs_and_marks_new_files(self):
        repo = self._init_repo()
        r = run("server", "deploy-plan", repo, "--since", "live", code=0)
        self.assertEqual(r["safe_files"], ["resources/[local]/shop/extra.lua", "resources/[local]/shop/server.lua"])
        self.assertEqual(r["new_files"], ["resources/[local]/shop/extra.lua"])
        self.assertIn("PLAN.md", r["not_for_the_server"])
        self.assertIn("docs/note.md", r["not_for_the_server"])
        self.assertEqual(r["blocked_server_owned"], ["resources/[local]/shop/calibration.json"])

    def test_server_push_dry_run_and_refuses_inside_repo(self):
        repo = self._init_repo()
        plan = run("server", "push", "--server", repo, "--base", "resources", "--since", "live", "--dry-run", code=0)
        self.assertEqual(len(plan["files"]), 2)
        self.assertEqual(plan["new_files"], ["resources/[local]/shop/extra.lua"])
        self.assertIn("PLAN.md", plan["not_for_the_server"])
        self.assertIn("resources/[local]/shop/calibration.json", plan["blocked_server_owned"])
        bad = run("server", "push", "--server", repo, "--base", "resources", "--test", repo / "sub", code=2)
        self.assertFalse(bad["ok"])

    def test_server_push_local_sftp_rehearsal(self):
        try:
            spush._find_sftp()
            spush._find_sftp_server()
        except Exception as e:
            self.skipTest(str(e))
        repo = self._init_repo()
        remote = Path(tempfile.mkdtemp(prefix="forge-remote-"))
        self.addCleanup(shutil.rmtree, remote, ignore_errors=True)
        r_dir = remote / "resources" / "[local]" / "shop"
        r_dir.mkdir(parents=True)
        # 1. Foreign change refused
        (r_dir / "server.lua").write_text("return 999\n", encoding="utf-8", newline="\n")
        ref = spush.push(repo, base="resources", since="live", test_dir=str(remote))
        self.assertFalse(ref["ok"])
        self.assertEqual(ref["uploaded"], 0)
        self.assertIn("resources/[local]/shop/server.lua", ref["foreign_changes"])
        # 2. Normal upload (2 of 2 incl. new file)
        (r_dir / "server.lua").write_text("return 1\n", encoding="utf-8", newline="\n")
        up = spush.push(repo, base="resources", since="live", test_dir=str(remote))
        self.assertTrue(up["ok"], up)
        self.assertEqual(up["uploaded"], 2)
        self.assertEqual((r_dir / "server.lua").read_text(encoding="utf-8"), "return 2\n")
        self.assertEqual((r_dir / "extra.lua").read_text(encoding="utf-8"), "return 3\n")
        # 3. Idempotent repeat
        rep = spush.push(repo, base="resources", since="live", test_dir=str(remote))
        self.assertTrue(rep["ok"], rep)
        # 4. Undo restores old bytes
        undo = spush.push(repo, base="resources", since="live", undo=True, test_dir=str(remote))
        self.assertTrue(undo["ok"], undo)
        self.assertEqual((r_dir / "server.lua").read_text(encoding="utf-8"), "return 1\n")


class SimAndLintLessons(Temp):
    @needs("sim")
    def test_invoke_native_pointer_value_defaults(self):
        res = self.resource("hb", {
            "client.lua": "",
            "tests/hb_spec.lua": (
                "describe('head blend', function()\n"
                "  it('returns pointer defaults instead of nil', function()\n"
                "    local sim = Sim.new({ resources = { 'hb' }, players = 1 })\n"
                "    local p = sim.players[1] or sim:join()\n"
                "    local a, g, s = p:eval('hb', [[\n"
                "      local v1, v2, v3, v4, v5, v6, v7, v8, v9 = Citizen.InvokeNative(0x2746BD9D88C5C5D0, PlayerPedId(),\n"
                "        Citizen.PointerValueIntInitialized(0), Citizen.PointerValueIntInitialized(0),\n"
                "        Citizen.PointerValueIntInitialized(0), Citizen.PointerValueIntInitialized(0),\n"
                "        Citizen.PointerValueIntInitialized(0), Citizen.PointerValueIntInitialized(0),\n"
                "        Citizen.PointerValueFloatInitialized(0.0), Citizen.PointerValueFloatInitialized(0.0),\n"
                "        Citizen.PointerValueFloatInitialized(0.0))\n"
                "      return type(v1), type(v7), string.sub(tostring(v7), 1, 3)\n"
                "    ]])\n"
                "    expect(a):is('number')\n"
                "    expect(g):is('number')\n"
                "    expect(#s > 0):is(true)\n"
                "    local n, z = p:eval('hb', [[\n"
                "      local r = { Citizen.InvokeNative(0xC906A7DAB05C8D2B, 0.0, 0.0, 100.0, Citizen.PointerValueFloat(), false) }\n"
                "      return #r, math.type(r[1])\n"
                "    ]])\n"
                "    expect(n):is(1)\n"
                "    expect(z):is('float')\n"
                "    local m = p:eval('hb', [[\n"
                "      local r = { Citizen.InvokeNative(0xC906A7DAB05C8D2B, 0.0, 0.0, 100.0, Citizen.PointerValueFloat(), false, Citizen.ReturnResultAnyway()) }\n"
                "      return #r\n"
                "    ]])\n"
                "    expect(m):is(2)\n"
                "  end)\n"
                "end)\n"
            ),
        })
        r = run("test", res, code=0)
        self.assertEqual(r["passed"], 1)

    @needs("sim")
    def test_against_compares_old_and_new(self):
        repo = self.dir / "ag"
        repo.mkdir()
        git = shutil.which("git")

        def g(*args):
            subprocess.run([git, "-C", str(repo), *args], capture_output=True, text=True, check=True)

        g("init")
        g("config", "user.email", "t@example.invalid")
        g("config", "user.name", "Test")
        g("config", "core.autocrlf", "false")
        (repo / "fxmanifest.lua").write_text("fx_version 'cerulean'\ngame 'gta5'\nserver_script 'server.lua'\n", encoding="utf-8", newline="\n")
        (repo / "server.lua").write_text("exports('double', function(n) return n end)\nexports('same', function(n) return n + 1 end)\n", encoding="utf-8", newline="\n")
        (repo / "tests").mkdir()
        (repo / "tests" / "calc_spec.lua").write_text(
            "describe('calc', function()\n"
            "  it('double works', function() local s = Sim.new({ resources = { 'ag' } }) expect(s:export('ag', 'double', 3)):is(6) end)\n"
            "  it('same works', function() local s = Sim.new({ resources = { 'ag' } }) expect(s:export('ag', 'same', 3)):is(4) end)\n"
            "end)\n",
            encoding="utf-8",
            newline="\n",
        )
        g("add", "-A")
        g("commit", "-m", "buggy")
        (repo / "server.lua").write_text("exports('double', function(n) return n * 2 end)\nexports('same', function(n) return n + 1 end)\n", encoding="utf-8", newline="\n")
        g("add", "-A")
        g("commit", "-m", "fixed")

        r = run("test", repo, "--against", "HEAD~1", code=0)
        self.assertEqual(r["before"]["passed"], 1)
        self.assertEqual(r["before"]["failed"], 1)
        self.assertEqual(r["after"]["passed"], 2)
        self.assertEqual(len(r["fixed"]), 1)
        self.assertEqual(len(r["unchanged_pass"]), 1)

    def test_client_nan_guarded_wrapper(self):
        guarded = self.resource("gbank", {
            "server.lua": (
                "local handlers = {}\n"
                "local wallet = {}\n"
                "local function clean(v)\n"
                "  if type(v) == 'number' then return v == v and math.abs(v) ~= math.huge end\n"
                "  return true\n"
                "end\n"
                "local function register(name, fn) handlers[name] = fn end\n"
                "RegisterNetEvent('gbank:call', function(name, ...)\n"
                "  local src = source\n"
                "  local args = { ... }\n"
                "  for i = 1, #args do if not clean(args[i]) then return end end\n"
                "  if handlers[name] then handlers[name](src, table.unpack(args)) end\n"
                "end)\n"
                "register('withdraw', function(src, amount)\n"
                "  amount = tonumber(amount)\n"
                "  if not amount or amount <= 0 or amount > 5000 then return end\n"
                "  if wallet[src] < amount then return end\n"
                "  wallet[src] = wallet[src] - amount\n"
                "end)\n"
            ),
        })
        rg = run("check", guarded)
        nan_g = [f for f in rg.get("findings", []) if f["rule"] == "CLIENT-NAN"]
        self.assertEqual(nan_g, [], nan_g)

        unguarded = self.resource("ubank", {
            "server.lua": (
                "local handlers = {}\n"
                "local wallet = {}\n"
                "local function register(name, fn) handlers[name] = fn end\n"
                "RegisterNetEvent('ubank:call', function(name, ...)\n"
                "  local src = source\n"
                "  if handlers[name] then handlers[name](src, ...) end\n"
                "end)\n"
                "register('withdraw', function(src, amount)\n"
                "  amount = tonumber(amount)\n"
                "  if not amount or amount <= 0 or amount > 5000 then return end\n"
                "  if wallet[src] < amount then return end\n"
                "  wallet[src] = wallet[src] - amount\n"
                "end)\n"
            ),
        })
        ru = run("check", unguarded)
        nan_u = [f for f in ru.get("findings", []) if f["rule"] == "CLIENT-NAN"]
        self.assertTrue(len(nan_u) >= 1, ru)


if __name__ == "__main__":
    unittest.main()
