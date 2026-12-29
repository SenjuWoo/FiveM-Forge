"""Hosted SFTP mailbox (`forge-mailbox` + `server mailbox`): simulator, genuine FXServer and SFTP rehearsal."""
import json
import shutil
import subprocess
import sys
import threading
import time
import unittest
from pathlib import Path

from support import ROOT, Temp, needs, repository, run

sys.path.insert(0, str(ROOT / "src"))
from fivemforge import realrun  # noqa: E402
from fivemforge.resources import Resource  # noqa: E402
from fivemforge.server import mailbox  # noqa: E402
from fivemforge.util import ForgeError  # noqa: E402

MAILBOX_SRC = ROOT / "src" / "fivemforge" / "live" / "forge-mailbox"


def _copy_mailbox(dest: Path) -> Path:
    dest.mkdir(parents=True, exist_ok=True)
    shutil.copytree(MAILBOX_SRC, dest / "forge-mailbox")
    return dest / "forge-mailbox"


class MailboxSimulator(Temp):
    @needs("sim")
    def test_startup_id_skip_half_json_masking_sql_and_reload(self):
        srv = self.dir / "srv"
        res_dir = srv / "resources"
        mbox = _copy_mailbox(res_dir)
        # Pre-existing request.json should be remembered at startup and NOT replayed.
        (mbox / "request.json").write_text(json.dumps({"id": "old-id", "op": "lua", "args": {"code": "print('REPLAYED')"}}), encoding="utf-8")
        self.resource("srv/resources/demo", {"server.lua": "print('demo started ok')\n"})
        self.resource("srv/resources/dep", {"server.lua": "print('dep started ok')\n"}, "dependencies { 'demo' }\n")
        self.resource("srv/resources/leaf", {"server.lua": "print('leaf started ok')\n"}, "dependencies { 'dep' }\n")
        self.resource("srv/resources/silent_fail", {"server.lua": "if GlobalState.fail_silent then error('') end\n"})
        self.resource("srv/resources/some%20map%20v1.1", {"server.lua": "print('map started')\n"})
        self.write(
            "srv/server.cfg",
            "\n".join([
                "sv_maxClients 32",
                "add_ace resource.forge-mailbox command.refresh allow",
                "ensure forge-mailbox",
                "ensure leaf",
                "ensure demo",
                "ensure dep",
                "ensure silent_fail",
                "ensure some%20map%20v1.1",
                "",
            ]),
        )
        self.write(
            "srv/tests/mailbox_spec.lua",
            """
describe('forge-mailbox', function()
    local sim

    local function send(req)
        local body = type(req) == 'string' and req or json.encode(req)
        sim:eval('forge-mailbox', 'SaveResourceFile("forge-mailbox", "request.json", ..., -1)', body)
        sim:advance(600)
        local raw = sim:file('forge-mailbox', 'answer.json')
        return raw and json.decode(raw) or nil
    end

    before_each(function()
        sim = Sim.new()
        sim:advance(600)
    end)

    it('remembers startup id and ignores half-written JSON', function()
        expect(sim:file('forge-mailbox', 'answer.json')):is(nil)
        expect(send('{ "id": "broken"')):is(nil)
        local s = send({ id = 'r1', op = 'status' })
        expect(s.ok):is(true)
        expect(s.result.bridge):is('forge-mailbox')
        expect(s.result.can_refresh):is(true)
    end)

    it('masks keys, webhooks, mysql URLs, passwords and public IPs in console', function()
        local res = send({
            id = 'r2',
            op = 'lua',
            args = {
                code = [[
                    print('key cfxk_ABCDEF123456_999999')
                    print('hook https://discord.com/api/webhooks/12345/secretToken')
                    print('db mysql://user:pass@db.example/main password=supersecret')
                    print('ip 203.0.113.42 vs 127.0.0.1')
                    return 42
                ]]
            }
        })
        expect(res.ok):is(true)
        expect(res.result.value):is(42)
        local con = send({ id = 'r3', op = 'console', args = { tail = 50 } })
        local joined = table.concat(con.result.lines, '\\n')
        expect(joined):has('[redacted:key]')
        expect(joined):has('[redacted:webhook]')
        expect(joined):has('[redacted:mysql]')
        expect(joined):has('password=[redacted]')
        expect(joined):has('[redacted:ip]')
        expect(joined):has('127.0.0.1')
    end)

    it('masks secrets in values, rows and fields, however a script carries them out', function()
        sim:convar('sv_licenseKey', 'cfxk_ABCDEF123456_zzz')
        sim:convar('rcon_password', 'open%sesame-42')
        local r = send({ id = 's1', op = 'lua', args = { code = [[
            return { note = 'the word is ' .. GetConvar('rcon_password', ''), deep = { { 'x ' .. GetConvar('sv_licenseKey', '') } },
                     api_token = 'abcdefghijklmnop', key = 'E', webhook = 'x', price = 12 }
        ]] } })
        local v = r.result.value
        expect(v.note):is('the word is [redacted:setting]')
        expect(v.deep[1][1]):has('[redacted')
        expect(v.api_token):is('[redacted]')
        expect(v.webhook):is('[redacted]')
        expect(v.key):is('E')
        expect(v.price):is(12)
    end)

    it('ends when the console is quiet and tells errors of others apart', function()
        local r = send({ id = 'q1', op = 'reload', args = { resources = { 'silent_fail' }, wait_ms = 6000 } })
        sim:advance(3000)
        r = json.decode(sim:file('forge-mailbox', 'answer.json'))
        expect(r.id):is('q1')
        expect(r.ok):is(true)
        expect(r.result.waited_ms < 2000):is(true)
    end)

    it('refuses mutating SQL, protected reload, and non-staff client Lua', function()
        local bad_sql = send({ id = 'r4', op = 'sql', args = { query = 'DELETE FROM players' } })
        expect(bad_sql.ok):is(false)
        expect(bad_sql.error):has('read-only')

        local multi_sql = send({ id = 'r5', op = 'sql', args = { query = 'SELECT 1; DROP TABLE users' } })
        expect(multi_sql.ok):is(false)
        expect(multi_sql.error):has('multiple SQL')

        for _, prot in ipairs({ 'forge-mailbox', 'oxmysql', 'qbx_core', 'ox_lib' }) do
            local r = send({ id = 'p_' .. prot, op = 'reload', args = { resources = { prot } } })
            expect(r.ok):is(false)
            expect(r.error):has('protected')
        end

        local guest = sim:join({ name = 'Guest' })
        local cl = send({ id = 'r6', op = 'client_lua', args = { player = guest.id, code = 'return 1' } })
        expect(cl.ok):is(false)
        expect(cl.error):has('staff permission')
    end)

    it('returns lua errors with traceback', function()
        local bad = send({ id = 'r7', op = 'lua', args = { code = 'local function boom() error("kaboom") end boom()' } })
        expect(bad.ok):is(false)
        expect(bad.error):has('kaboom')
        expect(bad.error):has('stack traceback')
    end)

    it('reloads a 3-resource transitive dependency chain even when listed out of order', function()
        local r = send({ id = 'r8', op = 'reload', args = { resources = { 'demo' }, wait_ms = 0 } })
        expect(r.ok):is(true)
        local seen = {}
        for _, name in ipairs(r.result.restarted) do seen[name] = true end
        expect(seen.demo):is(true)
        expect(seen.dep):is(true)
        expect(seen.leaf):is(true)
        expect(r.result.states.demo):is('started')
        expect(r.result.states.dep):is('started')
        expect(r.result.states.leaf):is('started')
    end)

    it('fails reload when a resource stays stopped silently', function()
        sim:mock('StartResource', false, 'server')
        local r = send({ id = 'r9', op = 'reload', args = { resources = { 'silent_fail' }, wait_ms = 0 } })
        expect(r.ok):is(false)
        expect(r.result.not_started[1]):is('silent_fail')
        expect(r.result.errors[1]):has('silent_fail')
    end)

    it('checks for players again before the first stop of an empty-server reload', function()
        sim:join('Guest')
        local r = send({ id = 'late-join', op = 'reload', args = { resources = { 'demo' }, require_empty = true, wait_ms = 0 } })
        expect(r.ok):is(false)
        expect(r.result.skipped):is(true)
        expect(r.result.errors[1]):has('player joined')
        expect(sim:eval('forge-mailbox', 'GetResourceState("demo")')):is('started')
    end)

    it('reports space-encoded resources in status', function()
        local s = send({ id = 'r10', op = 'status' })
        expect(s.ok):is(true)
        local found = false
        for _, name in ipairs(s.result.spaced_resources or {}) do
            if name == 'some%20map%20v1.1' then found = true end
        end
        expect(found):is(true)
    end)

    it('skips ExecuteCommand refresh when refresh=false even without refresh ACE', function()
        local calls = sim:watch('ExecuteCommand')
        sim:mock('IsPrincipalAceAllowed', false, 'server')
        local r = send({ id = 'r11', op = 'reload', args = { resources = { 'demo' }, refresh = false, wait_ms = 0 } })
        expect(r.ok):is(true)
        expect(r.result.refreshed):is(false)
        local sawRefresh = false
        for _, c in ipairs(calls) do
            if c.args and c.args[1] == 'refresh' then sawRefresh = true end
        end
        expect(sawRefresh):is(false)
    end)

    it('recovers previously started space-encoded resources dropped by refresh', function()
        local dropped = false
        sim:mock('ExecuteCommand', function(line)
            if line == 'refresh' and not dropped then
                dropped = true
                sim:eval('forge-mailbox', 'StopResource("some%20map%20v1.1")')
            end
        end, 'server')
        local r = send({ id = 'r12', op = 'reload', args = { resources = { 'demo' }, refresh = true, wait_ms = 0 } })
        expect(r.ok):is(true)
        local recovered = false
        for _, name in ipairs(r.result.recovered or {}) do
            if name == 'some%20map%20v1.1' then recovered = true end
        end
        expect(recovered):is(true)
        expect(r.result.states['some%20map%20v1.1']):is('started')
        expect(sim:eval('forge-mailbox', 'GetResourceState("some%20map%20v1.1")')):is('started')
    end)

    it('lists online players with coords, bucket, ping and staff flag', function()
        local staff = sim:join({ name = 'Boss' })
        local guest = sim:join({ name = 'Newbie' })
        sim:eval('forge-mailbox', ('ExecuteCommand("add_ace identifier.license:%s group.admin allow")'):format(staff.license or ''))
        sim:eval('forge-mailbox', ('SetPlayerRoutingBucket(%d, 42)'):format(guest.id))
        local r = send({ id = 'r13', op = 'players' })
        expect(r.ok):is(true)
        expect(r.result.count):is(2)
        local byId = {}
        for _, p in ipairs(r.result.players or {}) do byId[p.id] = p end
        expect(byId[guest.id].name):is('Newbie')
        expect(byId[guest.id].bucket):is(42)
        expect(byId[guest.id].staff):is(false)
        expect(type(byId[guest.id].coords[1])):is('number')
    end)

    it('reads and sets runtime convars while refusing secrets and startup-only settings', function()
        local rd = send({ id = 'r14', op = 'convar', args = { name = 'sv_maxClients' } })
        expect(rd.ok):is(true)
        expect(rd.result.value):is('32')
        expect(rd.result.changed):is(false)

        local st = send({ id = 'r15', op = 'convar', args = { name = 'shop_tax', value = '7', replicated = true } })
        expect(st.ok):is(true)
        expect(st.result.value):is('7')
        expect(st.result.replicated):is(true)
        expect(st.result.changed):is(true)

        for _, bad in ipairs({ 'sv_licenseKey', 'mysql_connection_string', 'rcon_password' }) do
            local r = send({ id = 'sec_' .. bad, op = 'convar', args = { name = bad } })
            expect(r.ok):is(false)
            expect(r.error):has('secret')
        end
        for _, locked in ipairs({ 'onesync', 'sv_enforceGameBuild', 'sv_maxClients' }) do
            local r = send({ id = 'lock_' .. locked, op = 'convar', args = { name = locked, value = '1' } })
            expect(r.ok):is(false)
            expect(r.error):has('startup')
        end
    end)
end)
""",
        )
        # Note: if sim:setFile / sim:file are not exposed in sim api, we check failure cleanly.
        out = run("test", srv / "tests/mailbox_spec.lua", code=0)
        self.assertEqual(out["failed"], 0, out)


class MailboxReal(Temp):
    @needs("fxserver")
    def test_genuine_fxserver_mailbox_tasks(self):
        mbox = _copy_mailbox(self.dir)
        res = realrun.run(
            Resource(mbox),
            seconds=6,
            lua=[
                "local n = GetCurrentResourceName() "
                "SaveResourceFile(n, 'request.json', json.encode({id='fx1', op='status'}), -1) "
                "Wait(800) "
                "local a1 = json.decode(LoadResourceFile(n, 'answer.json') or '{}') "
                "return tostring(a1.ok) .. ':' .. tostring(a1.result and a1.result.bridge)",
                "local n = GetCurrentResourceName() "
                "SaveResourceFile(n, 'request.json', json.encode({id='fx2', op='lua', args={code='return 6 * 7'}}), -1) "
                "Wait(800) "
                "local a2 = json.decode(LoadResourceFile(n, 'answer.json') or '{}') "
                "return tostring(a2.ok) .. ':' .. tostring(a2.result and a2.result.value)",
                "local n = GetCurrentResourceName() "
                "SaveResourceFile(n, 'request.json', json.encode({id='fx3', op='lua', args={code='error(\"boom\")'}}), -1) "
                "Wait(800) "
                "local a3 = json.decode(LoadResourceFile(n, 'answer.json') or '{}') "
                "return tostring(a3.ok) .. ':' .. tostring((a3.error or ''):find('boom') ~= nil)",
                "local n = GetCurrentResourceName() "
                "SaveResourceFile(n, 'request.json', json.encode({id='fx4', op='reload', args={resources={'oxmysql'}}}), -1) "
                "Wait(800) "
                "local a4 = json.decode(LoadResourceFile(n, 'answer.json') or '{}') "
                "return tostring(a4.ok) .. ':' .. tostring((a4.error or ''):find('protected') ~= nil)",
            ],
        )
        out = "\n".join(res.get("lines") or [])
        self.assertIn("true:monitor", out, out[-1500:])
        self.assertIn("true:42", out, out[-1500:])
        self.assertIn("false:true", out, out[-1500:])


class _FakeBridge(threading.Thread):
    """Watches `<root>/resources/forge-mailbox/request.json` and answers like `server.lua`."""

    def __init__(self, mbox_dir: Path, reload_ok: bool = True, players: int = 2,
                 spaced_resources: list[str] | None = None):
        super().__init__(daemon=True)
        self.mbox_dir = mbox_dir
        self.reload_ok = reload_ok
        self.players = players
        self.spaced_resources = list(spaced_resources or [])
        self.stop_event = threading.Event()
        self.seen_ops: list[str] = []
        self.seen_reloads: list[dict] = []
        self.last_id = None

    def run(self):
        req_file = self.mbox_dir / "request.json"
        ans_file = self.mbox_dir / "answer.json"
        while not self.stop_event.is_set():
            if req_file.is_file():
                try:
                    data = json.loads(req_file.read_text(encoding="utf-8"))
                except (OSError, ValueError):
                    time.sleep(0.03)
                    continue
                rid = data.get("id")
                if rid and rid != self.last_id:
                    self.last_id = rid
                    op = data.get("op")
                    self.seen_ops.append(op)
                    if op == "status":
                        ans = {
                            "id": rid,
                            "ok": True,
                            "result": {
                                "bridge": "forge-mailbox",
                                "can_refresh": True,
                                "players": self.players,
                                "spaced_resources": self.spaced_resources,
                            },
                        }
                    elif op == "players":
                        ans = {
                            "id": rid,
                            "ok": True,
                            "result": {
                                "count": self.players,
                                "players": [{"id": 1, "name": "Alice", "ping": 24, "coords": [10.0, 20.0, 30.0], "bucket": 0, "staff": True}][:self.players],
                            },
                        }
                    elif op == "convar":
                        a = data.get("args") or {}
                        ans = {
                            "id": rid,
                            "ok": True,
                            "result": {"name": a.get("name"), "value": a.get("value") if a.get("value") is not None else "5", "changed": a.get("value") is not None, "replicated": bool(a.get("replicated"))},
                        }
                    elif op == "client_shot":
                        # Minimal valid 1x1 PNG
                        import base64
                        png_b64 = base64.b64encode(
                            b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x02\x00\x00\x00\x90wS\xde"
                            b"\x00\x00\x00\x0cIDATx\x9cc\xf8\xcf\xc0\x00\x00\x03\x01\x01\x00\x18\xdd\x8d\xb0"
                            b"\x00\x00\x00\x00IEND\xaeB`\x82"
                        ).decode("ascii")
                        ans = {
                            "id": rid,
                            "ok": True,
                            "result": {"image": "data:image/png;base64," + png_b64, "width": 1, "height": 1, "pos": [1.0, 2.0, 3.0]},
                        }
                    elif op == "lua":
                        ans = {"id": rid, "ok": True, "result": {"value": 99, "output": []}}
                    elif op == "reload":
                        self.seen_reloads.append(dict(data.get("args") or {}))
                        if self.reload_ok:
                            ans = {"id": rid, "ok": True, "result": {"restarted": data["args"]["resources"], "errors": []}}
                        else:
                            # First reload fails; rollback reload succeeds.
                            self.reload_ok = True
                            ans = {"id": rid, "ok": False, "error": "SCRIPT ERROR: @shop/server.lua:1: syntax"}
                    else:
                        ans = {"id": rid, "ok": False, "error": f"unknown op {op}"}
                    ans_file.write_text(json.dumps(ans), encoding="utf-8")
            time.sleep(0.03)


class MailboxSftpRehearsal(Temp):
    def _git(self, repo: Path, *args):
        return subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True).stdout.decode()

    def _make_repo(self) -> tuple[Path, Path]:
        repo = self.dir / "repo"
        remote = self.dir / "remote"
        shop = repo / "resources" / "[local]" / "shop"
        shop.mkdir(parents=True)
        (shop / "fxmanifest.lua").write_text("fx_version 'cerulean'\ngame 'gta5'\nserver_script 'server.lua'\n", encoding="utf-8")
        (shop / "server.lua").write_text("return 1\n", encoding="utf-8")
        repository(repo)
        self._git(repo, "add", "-A")
        self._git(repo, "commit", "-m", "v1")
        self._git(repo, "tag", "live")

        (remote / "resources" / "[local]" / "shop").mkdir(parents=True)
        (remote / "resources" / "[local]" / "shop" / "fxmanifest.lua").write_text(
            "fx_version 'cerulean'\ngame 'gta5'\nserver_script 'server.lua'\n", encoding="utf-8"
        )
        (remote / "resources" / "[local]" / "shop" / "server.lua").write_text("return 1\n", encoding="utf-8")
        _copy_mailbox(remote / "resources")
        return repo, remote

    def test_init_status_queue_and_push_happy_path(self):
        repo, remote = self._make_repo()
        # Init resource
        (self.dir / "srv/resources").mkdir(parents=True)
        named = run("server", "mailbox", "init", self.dir / "srv", code=0)  # a server folder: below resources, where the server looks
        self.assertEqual(Path(named["installed"]), self.dir / "srv/resources/[dev]/forge-mailbox")
        self.assertIn("[dev]/forge-mailbox", named["next"])
        init_res = run("server", "mailbox", "init", "--out", self.dir / "init_out", code=0)
        self.assertTrue((Path(init_res["installed"]) / "server.lua").is_file())
        self.assertIn("add_ace resource.forge-mailbox command.refresh allow", init_res["server_cfg"])

        # Commit a live-reloadable script change
        (repo / "resources" / "[local]" / "shop" / "server.lua").write_text("return 2\n", encoding="utf-8")
        self._git(repo, "add", "-A")
        self._git(repo, "commit", "-m", "v2")

        bridge = _FakeBridge(remote / "resources" / "forge-mailbox")
        bridge.start()
        try:
            # Dry run
            dry = mailbox.push_live(repo, base="resources", dry_run=True, test_dir=str(remote))
            self.assertTrue(dry["ok"])
            self.assertTrue(dry["dry_run"])

            # Single persistent session handling status, lua, and queue jobs
            qdir = self.dir / "queue"
            (qdir / "in").mkdir(parents=True)
            (qdir / "in" / "01.json").write_text(json.dumps({"id": "j1", "op": "status"}), encoding="utf-8")
            (qdir / "in" / "02.json").write_text(json.dumps({"id": "j2", "op": "lua", "args": {"code": "return 99"}}), encoding="utf-8")
            (qdir / "in" / "03.json").write_text(json.dumps({"id": "j3", "op": "push", "repo": str(repo), "wait_ms": 0}), encoding="utf-8")
            with mailbox.MailboxSession(base="resources", test_dir=str(remote), repo=repo, poll_s=0.05) as mbox:
                res = mbox.serve_queue(qdir, max_jobs=3, poll_s=0.05)
            self.assertEqual(res["processed"], 3)
            self.assertTrue(json.loads((qdir / "out" / "j1.json").read_text())["ok"])
            self.assertEqual(json.loads((qdir / "out" / "j2.json").read_text())["result"]["value"], 99)
            self.assertTrue(json.loads((qdir / "out" / "j3.json").read_text())["ok"])
            self.assertEqual((remote / "resources" / "[local]" / "shop" / "server.lua").read_text(), "return 2\n")
            self.assertIn("reload", bridge.seen_ops)
        finally:
            bridge.stop_event.set()
            bridge.join(2)

    def test_push_refuses_foreign_edits_and_rolls_back_on_error(self):
        repo, remote = self._make_repo()
        (repo / "resources" / "[local]" / "shop" / "server.lua").write_text("return 2\n", encoding="utf-8")
        self._git(repo, "add", "-A")
        self._git(repo, "commit", "-m", "v2")

        # Foreign edit blocks upload
        (remote / "resources" / "[local]" / "shop" / "server.lua").write_text("return 999\n", encoding="utf-8")
        bridge = _FakeBridge(remote / "resources" / "forge-mailbox", reload_ok=False)
        bridge.start()
        try:
            refused = mailbox.push_live(repo, base="resources", test_dir=str(remote), wait_ms=0)
            self.assertFalse(refused["ok"])
            self.assertEqual(refused["uploaded"], 0)
            self.assertEqual((remote / "resources" / "[local]" / "shop" / "server.lua").read_text(), "return 999\n")

            # Restore baseline, then trigger reload error -> auto-rollback to "return 1\n"
            (remote / "resources" / "[local]" / "shop" / "server.lua").write_text("return 1\n", encoding="utf-8")
            rolled = mailbox.push_live(repo, base="resources", test_dir=str(remote), wait_ms=0)
            self.assertFalse(rolled["ok"])
            self.assertTrue(rolled["rolled_back"])
            self.assertEqual((remote / "resources" / "[local]" / "shop" / "server.lua").read_text(), "return 1\n")
        finally:
            bridge.stop_event.set()
            bridge.join(2)

    def test_queue_busy_lock_prevents_concurrent_sessions(self):
        repo, remote = self._make_repo()
        qdir = self.dir / "locked_queue"
        qdir.mkdir(parents=True)
        (qdir / "busy.lock").write_text("pid=999\n", encoding="utf-8")
        with mailbox.MailboxSession(base="resources", test_dir=str(remote), repo=repo, poll_s=0.05) as mbox:
            with self.assertRaises(ForgeError) as ctx:
                mbox.serve_queue(qdir, max_jobs=1, poll_s=0.05)
        self.assertIn("busy", str(ctx.exception))
        # Existing lock must NOT be removed by the refused session.
        self.assertTrue((qdir / "busy.lock").is_file())

    def test_push_refuses_protected_and_streamed(self):
        repo, _ = self._make_repo()
        core_dir = repo / "resources" / "qbx_core"
        core_dir.mkdir(parents=True)
        (core_dir / "fxmanifest.lua").write_text("fx_version 'cerulean'\ngame 'gta5'\n", encoding="utf-8")
        (core_dir / "server.lua").write_text("return 1\n", encoding="utf-8")
        self._git(repo, "add", "-A")
        self._git(repo, "commit", "-m", "protected")
        with self.assertRaises(ForgeError):
            mailbox.plan_push(repo, base="resources", bridge_name="forge-mailbox", since="live")

    def test_edit_only_push_skips_refresh_and_allows_online_players(self):
        repo, remote = self._make_repo()
        spaced = repo / "resources" / "[maps]" / "some map v1.1"
        spaced.mkdir(parents=True)
        (spaced / "fxmanifest.lua").write_text("fx_version 'cerulean'\ngame 'gta5'\n", encoding="utf-8")
        self._git(repo, "add", "-A")
        self._git(repo, "commit", "-m", "add spaced map before live")
        self._git(repo, "tag", "-f", "live")
        (repo / "resources" / "[local]" / "shop" / "server.lua").write_text("return 2\n", encoding="utf-8")
        self._git(repo, "add", "-A")
        self._git(repo, "commit", "-m", "edit only")

        plan = mailbox.plan_push(repo, base="resources", bridge_name="forge-mailbox", since="live")
        self.assertFalse(plan["needs_refresh"])
        self.assertEqual(plan["spaced_resources"], ["some map v1.1"])

        bridge = _FakeBridge(remote / "resources" / "forge-mailbox", players=2, spaced_resources=["some%20map%20v1.1"])
        bridge.start()
        try:
            res = mailbox.push_live(repo, base="resources", test_dir=str(remote), wait_ms=0)
            self.assertTrue(res["ok"], res)
            self.assertEqual(bridge.seen_reloads[-1].get("refresh"), False)
        finally:
            bridge.stop_event.set()
            bridge.join(2)

    def test_refresh_push_blocks_when_spaced_folder_and_players_online(self):
        repo, remote = self._make_repo()
        spaced = repo / "resources" / "[maps]" / "some map v1.1"
        spaced.mkdir(parents=True)
        (spaced / "fxmanifest.lua").write_text("fx_version 'cerulean'\ngame 'gta5'\n", encoding="utf-8")
        (repo / "resources" / "[local]" / "shop" / "extra.lua").write_text("return 3\n", encoding="utf-8")
        self._git(repo, "add", "-A")
        self._git(repo, "commit", "-m", "new file")

        bridge = _FakeBridge(remote / "resources" / "forge-mailbox", players=2, spaced_resources=["other%20map"])
        bridge.start()
        try:
            blocked = mailbox.push_live(repo, base="resources", test_dir=str(remote), wait_ms=0)
            self.assertFalse(blocked["ok"])
            self.assertEqual(blocked["uploaded"], 0)
            self.assertIn("some map v1.1", blocked["spaced_resources"])
            self.assertIn("other map", blocked["spaced_resources"])
            self.assertIn("some map v1.1", blocked["error"])
            self.assertFalse((remote / "resources" / "[local]" / "shop" / "extra.lua").exists())

            # Allowed with 0 players online
            bridge.players = 0
            ok_empty = mailbox.push_live(repo, base="resources", test_dir=str(remote), wait_ms=0)
            self.assertTrue(ok_empty["ok"], ok_empty)
            self.assertEqual(bridge.seen_reloads[-1].get("refresh"), True)
            self.assertTrue((remote / "resources" / "[local]" / "shop" / "extra.lua").is_file())

            # Allowed with force=True even when players are online
            (repo / "resources" / "[local]" / "shop" / "extra2.lua").write_text("return 4\n", encoding="utf-8")
            self._git(repo, "add", "-A")
            self._git(repo, "commit", "-m", "new file 2")
            bridge.players = 2
            ok_forced = mailbox.push_live(repo, base="resources", test_dir=str(remote), wait_ms=0, force=True)
            self.assertTrue(ok_forced["ok"], ok_forced)
            self.assertEqual(bridge.seen_reloads[-1].get("refresh"), True)
        finally:
            bridge.stop_event.set()
            bridge.join(2)

    def test_plan_push_warns_on_clothing_or_character_resource(self):
        repo, _ = self._make_repo()
        appear = repo / "resources" / "illenium-appearance"
        appear.mkdir(parents=True)
        (appear / "fxmanifest.lua").write_text("fx_version 'cerulean'\ngame 'gta5'\n", encoding="utf-8")
        (appear / "server.lua").write_text("return 1\n", encoding="utf-8")
        self._git(repo, "add", "-A")
        self._git(repo, "commit", "-m", "add appearance")
        plan = mailbox.plan_push(repo, base="resources", bridge_name="forge-mailbox", since="live")
        joined = " ".join(plan.get("warnings") or []).lower()
        self.assertIn("no saved look", joined)

    def test_batched_fetch_co_dependents_and_undo_live_push(self):
        repo, remote = self._make_repo()
        (repo / ".fivemforge.json").write_text(json.dumps({"co_dependents": {"shop": ["my_shops", "my_hud"]}}), encoding="utf-8")
        for extra in ("a.lua", "b.lua", "c.lua"):
            (repo / "resources" / "[local]" / "shop" / extra).write_text(f"return 'old_{extra}'\n", encoding="utf-8")
            (remote / "resources" / "[local]" / "shop" / extra).write_text(f"return 'old_{extra}'\n", encoding="utf-8")
        self._git(repo, "add", "-A")
        self._git(repo, "commit", "-m", "baseline extras")
        self._git(repo, "tag", "-f", "live")
        for extra in ("a.lua", "b.lua", "c.lua"):
            (repo / "resources" / "[local]" / "shop" / extra).write_text(f"return 'new_{extra}'\n", encoding="utf-8")
        (repo / "resources" / "[local]" / "shop" / "added.lua").write_text("return 'added'\n", encoding="utf-8")
        self._git(repo, "add", "-A")
        self._git(repo, "commit", "-m", "multi file edit + add")

        plan = mailbox.plan_push(repo, base="resources", bridge_name="forge-mailbox", since="live")
        self.assertEqual(plan["co_dependents"], ["my_hud", "my_shops"])
        self.assertEqual((plan["manifest"]["count"], len(plan["manifest"]["sha256"])), (4, 64))

        bridge = _FakeBridge(remote / "resources" / "forge-mailbox", players=2)
        bridge.start()
        try:
            res = mailbox.push_live(repo, base="resources", test_dir=str(remote), wait_ms=0)
            self.assertTrue(res["ok"], res)
            self.assertEqual(res["uploaded"], 4)
            self.assertEqual(res["manifest"]["sha256"], plan["manifest"]["sha256"])
            self.assertEqual(res["manifest"]["id"], plan["manifest"]["id"])
            self.assertEqual(bridge.seen_reloads[-1].get("dependents"), ["my_hud", "my_shops"])
            self.assertEqual((remote / "resources" / "[local]" / "shop" / "a.lua").read_text(), "return 'new_a.lua'\n")

            # Undo restores modified files and reports new file staying on server
            undone = run(
                "server", "mailbox", "push", "--undo", "--server", repo, "--base", "resources", "--test", remote, "--wait", "15",
                code=0,
            )
            self.assertTrue(undone["ok"], undone)
            self.assertEqual(undone["mode"], "mailbox-undo")
            self.assertEqual(undone["manifest"]["count"], 3)
            self.assertIn("resources/[local]/shop/added.lua", undone["stays_on_the_server"])
            self.assertEqual((remote / "resources" / "[local]" / "shop" / "a.lua").read_text(), "return 'old_a.lua'\n")
        finally:
            bridge.stop_event.set()
            bridge.join(2)

    def test_streamed_asset_push_requires_empty_server(self):
        repo, remote = self._make_repo()
        ydr = repo / "resources" / "[local]" / "shop" / "stream" / "prop.ydr"
        ydr.parent.mkdir(parents=True)
        ydr.write_bytes(b"RSC7fake")
        self._git(repo, "add", "-A")
        self._git(repo, "commit", "-m", "add streamed ydr")

        plan = mailbox.plan_push(repo, base="resources", bridge_name="forge-mailbox", since="live")
        self.assertTrue(plan["needs_empty_server"])
        self.assertTrue(plan["needs_refresh"])
        self.assertIn("resources/[local]/shop/stream/prop.ydr", plan["streamed_files"])

        bridge = _FakeBridge(remote / "resources" / "forge-mailbox", players=2)
        bridge.start()
        try:
            blocked = mailbox.push_live(repo, base="resources", test_dir=str(remote), wait_ms=0)
            self.assertFalse(blocked["ok"])
            self.assertEqual(blocked["uploaded"], 0)
            self.assertFalse((remote / "resources" / "[local]" / "shop" / "stream" / "prop.ydr").exists())

            bridge.players = 0
            ok_empty = mailbox.push_live(repo, base="resources", test_dir=str(remote), wait_ms=0)
            self.assertTrue(ok_empty["ok"], ok_empty)
            self.assertEqual(bridge.seen_reloads[-1].get("refresh"), True)
            self.assertTrue((remote / "resources" / "[local]" / "shop" / "stream" / "prop.ydr").is_file())
        finally:
            bridge.stop_event.set()
            bridge.join(2)

    def test_new_cli_subcommands_players_convar_reload_and_client_shot(self):
        repo, remote = self._make_repo()
        bridge = _FakeBridge(remote / "resources" / "forge-mailbox", players=1)
        bridge.start()
        try:
            pl = run("server", "mailbox", "players", "--base", "resources", "--test", remote, code=0)
            self.assertEqual(pl["result"]["count"], 1)
            self.assertEqual(pl["result"]["players"][0]["name"], "Alice")

            cv = run("server", "mailbox", "convar", "shop_tax", "9", "--replicated", "--base", "resources", "--test", remote, code=0)
            self.assertTrue(cv["result"]["changed"])
            self.assertTrue(cv["result"]["replicated"])
            self.assertEqual(cv["result"]["value"], "9")

            rl = run("server", "mailbox", "reload", "shop", "--server", repo, "--base", "resources", "--test", remote, code=0)
            self.assertTrue(rl["ok"], rl)
            self.assertEqual(bridge.seen_reloads[-1]["resources"], ["shop"])
            self.assertEqual(bridge.seen_reloads[-1]["refresh"], False)

            shot_out = self.dir / "shot.png"
            sh = run("server", "mailbox", "client-shot", "1", "--out", shot_out, "--base", "resources", "--test", remote, code=0)
            self.assertTrue(sh["ok"], sh)
            self.assertNotIn("image", sh)
            self.assertTrue(shot_out.read_bytes().startswith(b"\x89PNG\r\n\x1a\n"))
        finally:
            bridge.stop_event.set()
            bridge.join(2)


if __name__ == "__main__":
    unittest.main()
