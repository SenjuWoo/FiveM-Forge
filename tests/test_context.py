"""Cross-resource change impact, using only generated local fixtures."""
import json

from support import Temp, run


class Context(Temp):
    def test_resource_impact_and_alias(self):
        self.resource("store", {"server.lua": "exports('Buy', buy)\nRegisterNetEvent('shop:buy', buy)"}, "provide 'oldstore'")
        self.resource("market", {"server.lua": "exports['oldstore']:Buy(12)", "client.lua": "TriggerServerEvent('shop:buy', 12)"},
                      "dependencies {'store', 'db'}")
        self.resource("other", {"server.lua": "exports.other:Buy(2)\nTriggerClientEvent('shop:buy', -1)"})
        d = run("context", self.dir, "store", "--full", code=0)
        self.assertEqual(d["related"]["items"], ["market"])
        self.assertEqual(d["counts"], {"export": 2, "event": 2, "dependency": 1})
        rows = d["matches"]["items"]
        self.assertTrue(any(r["at"] == "market/server.lua:1" and r["target"] == "oldstore" for r in rows))
        self.assertTrue(any(r["at"] == "store/server.lua:2" and r["role"] == "define" for r in rows))
        self.assertTrue(any(r["name"] == "store" and r["at"] == "market/fxmanifest.lua:6" for r in rows))
        self.assertNotIn("other/", json.dumps(d))

    def test_a_name_nobody_uses_is_said(self):
        self.resource("till", {"server.lua": "TriggerEvent('till:open')"})
        d = run("context", self.dir, "till:close", code=0)
        self.assertIn("put together while running", d["note"])
        self.assertTrue(d["next"][0].startswith("fivemforge context "))
        self.assertNotIn("note", run("context", self.dir, "till:open", code=0))

    def test_callbacks_nui_and_commands(self):
        self.resource("till", {
            "client.lua": "RegisterNUICallback('order', cb)\nlib.callback.await('pay', false)\nExecuteCommand('shop 123')",
            "server.lua": "lib.callback.register('pay', fn)\nQBCore.Functions.CreateCallback('get', fn)\nESX.RegisterServerCallback('list', fn)",
            "web/main.js": "fetch(`https://${GetParentResourceName()}/order`, opts)",
            "server.js": "RegisterCommand('shop', fn, false);\nonNet('id', fn);",
            "client.js": "emitNet('id', 1); exports['till'].reset()",
        }, "file 'web/*.js'\nclient_script 'client.js'\nserver_script 'server.js'\nexport 'reset'")
        d = run("context", self.dir / "till", code=0)
        self.assertEqual(d["counts"], {"nui": 2, "callback": 4, "command": 2, "event": 2, "export": 2})
        self.assertNotIn("123", json.dumps(d))
        d = run("context", self.dir, "PAY", "--kind", "callback", code=0)
        self.assertEqual([r["side"] for r in d["matches"]["items"]], ["server", "client"])

    def test_only_real_calls_and_no_values(self):
        self.resource("base", {"server.lua": """
--[=[ RegisterCommand('fake', foo) ]=]
local label = "exports('fake', fn)"
local v = [[TriggerEvent('fake')]]
RegisterNetEvent('dynamic:' .. id, fn)
RegisterNetEvent(variable, fn)
TriggerEvent('one', 'unrelated-string')
exports('cfxk_' .. random, fn)
""", "unused.lua": "RegisterCommand('fake', fn)",
            "client.js": """/* emit('fake') */ const s = "onNet('fake', fn)"; emitNet("two", 'secret-value')"""
        }, "client_script 'client.js'")
        d = run("context", self.dir, "--full", code=0)
        self.assertEqual(sorted(r["name"] for r in d["matches"]["items"]), ["one", "two"])
        self.assertNotIn("secret-value", json.dumps(d))
        self.assertNotIn("unrelated-string", json.dumps(d))
        self.assertIn("dynamic", d["not_checked"])

    def test_profile_and_scope(self):
        self.write(".fivemforge.json", json.dumps({"skip": ["[unused]/*"], "ignore_dirs": ["tmp"]}))
        for name in ("[unused]/skip", "tmp/second", "keep", "keep2"):
            self.resource(name, {"shared.lua": "RegisterCommand('here', fn)"})
        d = run("context", self.dir, "--resource", "keep", code=0)
        self.assertEqual([r["resource"] for r in d["matches"]["items"]], ["keep"])
        self.assertEqual(d["scanned"]["files"], 1)
        self.assertEqual(run("context", self.dir, code=0)["matches"]["total"], 2)
        run("context", self.dir, "--resource", "unknown", code=2)

    def test_many_and_filtered(self):
        self.resource("crowd", {"client.lua": "\n".join(f"RegisterCommand('cmd{i}', fn)" for i in range(420))})
        d = run("context", self.dir, code=0)
        self.assertLess(len(json.dumps(d).encode()), 8000)
        self.assertEqual(d["matches"]["total"], 420)
        self.assertEqual(len(run("context", self.dir, "--limit", "2")["matches"]["items"]), 2)
        self.assertEqual(len(run("context", self.dir, "--full")["matches"]["items"]), 420)
        self.assertEqual(run("context", self.dir, "cmd2", "--exact")["matches"]["total"], 1)
        self.assertEqual(run("context", self.dir, "unknown")["matches"]["total"], 0)
        run("context", self.dir, "--limit", "0", code=2)

    def test_provided_alias_resolves_to_owner_and_reports_ambiguity(self):
        self.resource("ledger", {"server.lua": "exports('quote', quote)"}, "provide 'legacy-ledger'")
        self.resource("store", {"server.lua": "local q = exports['legacy-ledger']:quote()\nTriggerEvent('sale')"})
        self.resource("other", {"server.lua": "exports('legacy-ledger', f)"})
        d = run("context", self.dir, "legacy-ledger", "--full", code=0)
        self.assertEqual(d["mode"], "impact")
        self.assertIn("store/server.lua:1", [r["at"] for r in d["matches"]["items"]])
        self.assertIn("store", d["related"]["items"])
        literal = run("context", self.dir, "legacy-ledger", "--exact", "--full", code=0)
        self.assertEqual(literal["mode"], "symbols")
        self.assertEqual([(r["resource"], r["name"]) for r in literal["matches"]["items"]], [("other", "legacy-ledger")])
        self.resource("ledger2", {"server.lua": "exports('quote2', q2)"}, "provide 'legacy-ledger'")
        both = run("context", self.dir, "legacy-ledger", "--full", code=0)
        self.assertEqual(both["ambiguous"], {"legacy-ledger": ["ledger", "ledger2"]})

    def test_local_lua_api_aliases_are_followed_and_invalidated(self):
        self.resource("shop", {"server.lua": """local register = lib.callback.register
local await = lib.callback.await
register('shop:cached', handler)
await('shop:cached', false)
local gone = lib.callback.register
gone = other
gone('shop:lost', handler)
do
    local register = other
    register('shop:shadowed', handler)
end
register('shop:scoped', handler)
"""})
        d = run("context", self.dir, "--kind", "callback", "--full", code=0)
        self.assertEqual([(r["name"], r["role"]) for r in d["matches"]["items"]],
                         [("shop:cached", "define"), ("shop:scoped", "define"), ("shop:cached", "call")])
        self.assertEqual(d["skipped"]["unresolved_calls"], 2)

    def test_nui_urls_with_host_aliases_and_fragments(self):
        self.resource("screen", {
            "web/app.js": """fetch(`https://${GetParentResourceName()}/buy`)
fetch('https://' + GetParentResourceName() + '/sell')
const host = GetParentResourceName()
fetch(`https://${host}/use`)
fetch('https://' + host + '/pay')
$.post('https://' + host + '/join', data)
fetch('https://example.com/outside')
fetch(`https://${host}/${dynamic}`)
const mutable = GetParentResourceName()
mutable = 'elsewhere'
fetch(`https://${mutable}/wrong`)
"""
        }, "file 'web/*.js'")
        d = run("context", self.dir, "--kind", "nui", "--full", code=0)
        found = {r["name"]: r["at"] for r in d["matches"]["items"]}
        self.assertEqual(found, {
            "buy": "screen/web/app.js:1", "sell": "screen/web/app.js:2", "use": "screen/web/app.js:4",
            "pay": "screen/web/app.js:5", "join": "screen/web/app.js:6",
        })

    def test_static_edges_from_resource_and_server_root(self):
        self.write(".fivemforge.json", '{"skip":["[maps]/*"], "ignore_dirs":["private"]}')
        self.resource("resources/[maps]/town", {"client.lua": "TriggerServerEvent('order')"})
        self.resource("resources/private/backup", {"client.lua": "TriggerServerEvent('order')"})
        self.resource("resources/kitchen", {"server.lua": "RegisterNetEvent('order', fn)"})
        self.resource("resources/bistro", {"client.lua": "TriggerServerEvent('order')\nRegisterNUICallback('buy', cb)",
                                           "web.js": "const fetchNui = (key) => fetch(`https://${GetParentResourceName()}/${key}`); fetchNui('buy', data)"},
                      "file 'web.js'\nshared_script '@util/init.lua'\ndependency 'extra'")
        d = run("context", self.dir, "bistro", code=0)
        self.assertEqual(d["related"]["items"], ["extra", "kitchen", "util"])
        self.assertEqual(d["counts"], {"event": 2, "nui": 2, "dependency": 2})
        self.assertEqual(d["skipped"]["excluded_resources"], 2)
        self.assertEqual(run("context", self.dir, "order")["matches"]["total"], 2)

    def test_excluded_and_outside(self):
        self.write("outside.lua", "RegisterNetEvent('external', fn)")
        self.resource("box", {"server.lua": "RegisterNetEvent('inside', fn)"}, "server_script '../outside.lua'")
        self.resource("locked", {"server.lua": "RegisterNetEvent('ignored', fn)", ".fxap": "marker"})
        d = run("context", self.dir, code=0)
        self.assertEqual(d["skipped"], {"excluded_resources": 1, "outside": 1})
        self.assertEqual([r["name"] for r in d["matches"]["items"]], ["inside"])

    def test_a_linked_resource_is_scanned(self):
        import os
        import subprocess

        target = self.dir / "elsewhere" / "linked"
        self.resource("elsewhere/linked", {"server.lua": "RegisterNetEvent('job:start', fn)"})
        self.resource("server/resources/caller", {"client.lua": "TriggerServerEvent('job:start')"})
        link = self.dir / "server" / "resources" / "linked"
        if os.name == "nt":
            subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(target)], check=True, capture_output=True)
        else:
            os.symlink(target, link, target_is_directory=True)
        d = run("context", self.dir / "server", "job:start", "--full", code=0)
        self.assertEqual(sorted(r["role"] for r in d["matches"]["items"]), ["call", "define"])
        self.assertEqual(run("context", self.dir / "server", "--resource", "linked", code=0)["scanned"]["resources"], 1)
        link.rmdir() if os.name == "nt" else link.unlink()

    def test_methods_of_other_objects_are_no_events(self):
        self.resource("web", {"server.js": "req.on('data', f); process.on('exit', f); stream.emit('end'); module.exports.util.format('x')\n"
                                           "on('real', f); global.exports['other'].Thing()",
                              "client.lua": "exports.other:Str 'x'\nexports.other:Table{ a = 1 }\nAddEventHandler 'noparen'"},
                      "server_script 'server.js'")
        d = run("context", self.dir, "--full", code=0)
        self.assertEqual(sorted(r["name"] for r in d["matches"]["items"]), ["Str", "Table", "Thing", "noparen", "real"])

    def test_jquery_post_calls_a_nui_route(self):
        self.resource("page", {"web/a.js": "$.post(`https://${GetParentResourceName()}/close`, data)"}, "file 'web/a.js'")
        d = run("context", self.dir, "close", code=0)
        self.assertEqual([r["kind"] for r in d["matches"]["items"]], ["nui"])

    def test_omits_key_shaped_names_and_arguments(self):
        fake = "cfxk_" + "abcdefgh1234_000000"
        self.resource("example", {"server.lua": f"RegisterNetEvent('{fake}', fn)\nTriggerEvent('ready', '{fake}')"})
        d = run("context", self.dir, "--full", code=0)
        self.assertEqual(d["skipped"]["redacted"], 1)
        self.assertNotIn(fake, json.dumps(d))
        self.assertEqual([r["name"] for r in d["matches"]["items"]], ["ready"])

    def test_nui_forwarders_only(self):
        self.resource("screen", {
            "web/app.js": """
async function post(action, data = {}) {
    return fetch(`https://${GetParentResourceName()}/${action}`, {body: JSON.stringify(data)})
}
post('buy', cart)
axios.post('remote', cart)
post('prefix' + name, cart)
const send = (route, data) => fetch('https://' + GetParentResourceName() + '/' + route, data)
send('sell', data)
function bad(route) { fetch(`https://${GetParentResourceName()}/${other}`, route) }
bad('wrong', data)
// post('ghost', data)
const typo = "post('quoted', data)"
const api = GetParentResourceName();
const forward = async (name, payload) => {
    const result = await fetch(`https://${api}/${name}`, payload)
    return result.json()
}
forward("checkout", payload)
""",
            "web/unrelated.js": """
function post(action) { return fetch('https://example.com/' + action) }
post('unrelated')
function fetchNui(action) { return action }
fetchNui('noRoute')
const other = () => fetch(`https://${GetParentResourceName()}/ready`)
""",
        }, "files {'web/*.js'}")
        d = run("context", self.dir, "--kind", "nui", code=0)
        self.assertEqual([r["name"] for r in d["matches"]["items"]], ["buy", "checkout", "ready", "sell"])
        self.assertEqual(d["matches"]["items"][0]["at"], "screen/web/app.js:5")

    def test_impact_plan(self):
        for phrase in ("find event handlers for this event", "which resources call my export", "find every caller of this callback"):
            with self.subTest(phrase=phrase):
                self.assertEqual(run("plan", phrase, code=0)["route"], "change-impact")

    def test_guarded_parent_and_typescript(self):
        self.resource("store", {
            "app.js": """
const res = typeof GetParentResourceName === "function" ? GetParentResourceName() : "store"
function post(name){return fetch("https://"+res+"/"+name)}
post("cancel")
const winRes = typeof window.GetParentResourceName === "function" ? window.GetParentResourceName() : "store"
function postWin(name){return fetch("https://"+winRes+"/"+name)}
postWin("refresh")
// post("ignored")
const str = "post('fake')"
const remote = typeof other === "function" ? GetParentResourceName() : "store"
function bad(name){return fetch("https://"+remote+"/"+name)}
bad("wrong")
/* const mock = GetParentResourceName(); */
function fake(name){return fetch("https://"+mock+"/"+name)}
fake("never")
""",
            "view.tsx": """
const host: string = typeof GetParentResourceName === 'function' ? GetParentResourceName() : 'preview';
const send = (route: string) => fetch(`https://${host}/${route}`)
send("open")
""",
            "logic.ts": """onNet("buy", fn); // onNet("ignored", fn)""",
            "code.cs": 'RegisterCommand("ignored", fn)',
        }, "files {'app.js', 'view.tsx'}\nserver_scripts {'logic.ts', 'code.cs'}")
        d = run("context", self.dir, "--full", code=0)
        self.assertEqual([(r["name"], r["at"]) for r in d["matches"]["items"]],
                         [("buy", "store/logic.ts:1"), ("cancel", "store/app.js:4"), ("open", "store/view.tsx:4"), ("refresh", "store/app.js:7")])
        self.assertIn("C#", d["not_checked"])

    def test_import_sites_belong_to_consumer(self):
        self.resource("[libs]/ledger", {"rules.lua": "\nRegisterNetEvent('shop:import', fn)", "rules.ts": "emitNet('reply')"})
        self.resource("store", {}, "server_scripts {'@ledger/rules.lua', '@ledger/rules.lua'}\nclient_script '@ledger/rules.ts'")
        self.resource("other", {}, "shared_script '@ledger/rules.lua'")
        rows = run("context", self.dir, "shop:import", code=0)["matches"]["items"]
        self.assertEqual([(r["resource"], r["side"], r["at"]) for r in rows],
                         [("other", "shared", "[libs]/ledger/rules.lua:2"), ("store", "server", "[libs]/ledger/rules.lua:2")])
        self.assertEqual(run("context", self.dir, "reply")["matches"]["items"][0]["side"], "client")
        self.assertEqual(run("context", self.dir, "shop:import", "--resource", "store")["matches"]["total"], 0)

    def test_excluded_and_ambiguous_imports(self):
        self.write(".fivemforge.json", '{"skip":["private"]}')
        for name in ("private", "[first]/dup", "[second]/dup", "locked", "lib"):
            self.resource(name, {"rules.lua": "RegisterNetEvent('hidden', fn)"})
        self.write("locked/.fxap", "marker")
        self.resource("app", {}, """server_scripts {
            '@private/rules.lua', '@dup/rules.lua', '@locked/rules.lua', '@lib/../private/rules.lua',
            '@lib//rules.lua', '@lib/missing.lua', '@nowhere/rules.lua'
        }""")
        d = run("context", self.dir, "--kind", "event", code=0)
        self.assertEqual(d["matches"]["total"], 0)
        self.assertEqual(d["skipped"]["unresolved_imports"], 4)
        self.assertEqual(d["skipped"]["outside"], 2)
        self.assertEqual(d["skipped"]["missing"], 1)

    def test_match_pages(self):
        import shlex

        root = self.resource("space here", {"server.lua": "\n".join("TriggerEvent('same')" for _ in range(7))})
        args = ["context", root, "same", "--exact", "--kind", "event", "--resource", "space here"]
        page = run(*args, "--limit", "2", code=0)
        result = []
        for offset in (0, 2, 4, 6):
            matches = page["matches"]
            self.assertEqual((matches["offset"], matches["total"]), (offset, 7))
            result.extend(matches["items"])
            if offset < 6:
                page = run(*shlex.split(matches["next"])[1:], code=0)
        self.assertNotIn("next", matches)
        self.assertEqual(result, run(*args, "--full")["matches"]["items"])
        self.assertEqual(run(*args, "--offset", "20")["matches"]["items"], [])
        run(*args, "--offset", "-1", code=2)
