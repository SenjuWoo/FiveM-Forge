"""Every message of the scripting side leads to exactly one row of errors/code.json, and that row names the way out."""
import json
import re
import unittest

from support import Temp, needs, run

import fivemforge.guides as guides
from fivemforge.util import KNOWLEDGE, read_text

SAMPLES = {
    "event shop:buy was not safe for net": "RegisterNetEvent",
    "SCRIPT ERROR: @shop/server.lua:12: No such export GetStash in resource ox_inventory": "dependencies",
    "An error occurred while calling export `GetItem` in resource `ox_inventory`:": "SCRIPT ERROR line printed just before",
    "SCRIPT ERROR: @a/client.lua:1: attempt to index a nil value (global 'ESX')": "imports.lua",
    "SCRIPT ERROR: @a/client.lua:1: attempt to index a nil value (global 'QBCore')": "GetCoreObject",
    "SCRIPT ERROR: @a/server.lua:1: attempt to index a nil value (global 'MySQL')": "@oxmysql/lib/MySQL.lua",
    "SCRIPT ERROR: @a/client.lua:4: attempt to index a nil value (global 'os')": "only on the server",
    "SCRIPT ERROR: @a/client.lua:4: attempt to index a nil value (field '?')": "Config[key]",
    "attempt to index a nil value (local '(in)')": "check t first",
    "attempt to perform arithmetic on a nil value (field 'price')": "never set",
    "attempt to concatenate a nil value (local 'name')": "tostring",
    "attempt to compare nil with number": "no value",
    "attempt to compare two table values": "__le",
    "@a/client.lua:3: attempt to assign to const variable 'i'": "Lua 5.5",
    "attempt to mutate a vector value": "make a new one",
    "vector3 requires 1 or 3 values": "vec3(t.x, t.y, t.z)",
    "too many local variables (limit is 200) in main function near '='": "split the file",
    "@a/client.lua:9: syntax error near '..'": "a ~= b",
    "@a/client.lua:9: 'end' expected (to close 'function' at line 3) near <eof>": "open block",
    "@a/client.lua:1: unexpected symbol near '<\\239>'": "BOM",
    "Error parsing script client.lua in resource shop (@shop/client.lua:9: unfinished string)": "real compiler",
    "Error loading script server/main.lua in resource shop (Failed to load file)": "missing",
    "Failed to load script server/main.lua.": "missing",
    "could not find client_script `client/man.lua` (defined in fxmanifest.lua:9)": "matches nothing",
    "Could not parse resource metadata file resources/shop/fxmanifest.lua:4": "syntax error",
    "Resource shop does not specify an `fx_version` in fxmanifest.lua.": "cerulean",
    "Resource shop does not support the current game (gta5).": "gta5",
    "Couldn't find resource category [jobs].": "bracket folder",
    "Couldn't find resource shop.": "refresh",
    "Couldn't start resource shop.": "lines above",
    "Could not find dependency ox_lib for resource shop.": "folder name",
    "Resource 'shop' can't run:": "server build",
    "Resource radar (wk_wars2x) version 1.2 was blocked from starting, as it is affected by a critical security vulnerability:":
        "update the resource",
    "mono_rt2 is no longer supported since (2026-06-30), skipped loading a.net.dll.": "remove mono_rt2",
    "You lack the required entitlement to use shop": "escrow",
    "Failed to verify protected resource shop": ".fxap",
    "module 'utils' not found:": "ox_lib",
    "ox_lib must be started before this resource.": "ensure ox_lib",
    "callback event 'shop:stock' does not have a function to callback to and will instead await": "lib.callback.await",
    "callback event 'shop:stock:1' timed out": "nobody answered",
    "callback 'shop:stock' does not exist": "nobody answered",
    "Current execution context is not in the scheduler, you should use CreateThread / SetTimeout": "CreateThread",
    "attempt to yield across a C-call boundary": "cannot pause",
    "Cannot index a funcref": "call it",
    "type <thread> cannot be msgpack'd": "plain data",
    "type 'function' is not supported by JSON": "fields the page needs",
    "Cannot send a function reference over the network.": "Enhanced",
    "Error running call reference function for resource shop: unfinished": "handed to another resource",
    "Reliable network event overflow.": "75 events",
    "Reliable network event size overflow: shop:save": "TriggerLatentServerEvent",
    "Reliable server command overflow.": "ExecuteCommand",
    "Reliable state bag packet overflow.": "only when its value changes",
    "StateBags can't be modified from the client, because the StateBag strict mode is enabled. Disable it using setr": "safe setting",
    "server thread hitch warning: timer interval of 312 milliseconds": "fivemforge profile",
    "sync thread hitch warning: timer interval of 140 milliseconds": "host",
    "FiveM has stopped responding (script deadloop)": "without Wait",
    "FiveM has stopped responding": "Window Watchdog",
    "FiveM has stopped responding (DirectX query)": "GPU",
    "FiveM has stopped responding (NVIDIA drivers)": "471.68",
    "The game stopped responding for too long and needs to be restarted.": "window messages",
    "The game stopped responding for 62.4 seconds and will be restarted soon.": "SCRIPT THREAD INFO",
    "shop is taking 7.12 ms (or -31 FPS @ 60 Hz)": "6 ms",
    "Warning: sending large event shop:all (1540032 bytes). This may cause performance issues.": "TriggerLatentClientEvent",
    "TRIGGER_CLIENT_EVENT_INTERNAL: client 3 is not the same as the target 65537": "playerJoining",
    "TRIGGER_LATENT_CLIENT_EVENT_INTERNAL requires setr sv_enableNetEventReassembly true": "server.cfg",
    "NETWORK_GET_NETWORK_ID_FROM_ENTITY: no net object for entity (script id 1234)": "NetworkGetEntityIsNetworked",
    "CREATE_VEHICLE_SERVER_SETTER: Invalid entity type car": "automobile",
    "Error: No current resource manager.": "setImmediate",
    "Unhandled error during handling of unhandled promise rejection": "try",
    "Error: Cannot find module 'mysql2'": "bundle",
    "(node:151) [DEP0005] DeprecationWarning: Buffer() is deprecated due to security and usability issues. Please use the Buffer.alloc(), Buffer.allocUnsafe(), or Buffer.from() methods instead.": "screencapture",
    "at MultipartParser.initWithBoundary (@file:`screenshot-basic/dist/server.js`:25875:19)": "Buffer.alloc",
    "SyntaxError: Cannot use import statement outside a module": "CommonJS",
    "Error: Access to this API has been restricted. code: 'ERR_ACCESS_DENIED'": "add_filesystem_permission",
    "add_filesystem_permission is only executable before the server finished execution.": "above the ensure lines",
    "nil, Permission denied, 13": "sandbox",
    "Access denied for command resmon.": "developer mode",
    "No such command givecar.": "nobody registered",
    "TxdStore Pool Full, Size == 128192": "ran out of places",
    "ERR_STR_FAILURE: trying to add more assets to pgRawStreamer when it's already full (65535).": "65,535",
    "The CEF renderer process for shop ran out of memory": "13172",
    "No NUI callback captured: close": "RegisterNUICallback",
    "This application should be launched directly from the shell": "fivem://connect",
    "Server does not have a license key specified": "portal.cfx.re",
    "Invalid key format specified.": "portal.cfx.re",
    "unexpected character `?` (line 4)": "plain Lua",
    "@shop/server/db.lua:1: syntax error near '<\\1>'": "escrow_ignore",
    "bad binary format (forbidden)": "asset escrow",
    "mono_rt2 was requested for file Shop.net.dll but the value is missing or not accepted": "remove mono_rt2",
    "Error [ERR_REQUIRE_ASYNC_MODULE]: require() cannot be used on an ESM graph with top-level await.": "esbuild",
    "P/Invoke is not allowed. Defined at Shop.Native": "PublishReadyToRun",
    "Resource shop is using C# Legacy backwards compatibility mode": ".NET 10",
    "Native SET_ENTITY_HEALTH expected a integer but got a string. The argument[1] value was: '200'.": "tonumber",
    "Parser \"lua\" has failed: [string \"Resource Manifest\"]:4: '}' expected near 'file'": "names the line",
    "invalid cron expression. 'mon,wed' is not supported for wday": "Sunday is 1",
    "SCRIPT ERROR: <no error object>": "give it a text",
}


class CodeErrors(unittest.TestCase):
    def test_every_message_has_one_explanation(self):
        rows = json.loads(read_text(KNOWLEDGE / "errors" / "code.json"))
        for text, word in SAMPLES.items():
            with self.subTest(text=text):
                hits = [r for r in rows if re.search(r["match"], text, re.I)]
                self.assertEqual(1, len(hits), [r["match"] for r in hits])
                self.assertIn(word.lower(), (hits[0]["means"] + " " + hits[0]["fix"]).lower())

    def test_guides_named_exist(self):
        for row in guides.errors():
            if row.get("guide"):
                topic, _, part = row["guide"].partition("#")
                with self.subTest(match=row["match"]):
                    self.assertIn(topic, guides.guides())
                    if part:
                        self.assertIn(part, [guides.slug(h) for h, _ in guides.sections(guides.guides()[topic]["body"])])

    def test_a_log_with_several_messages(self):
        gone = run("explain", "Couldn't find resource hardcap.\nCouldn't find resource shop.")["items"]
        self.assertEqual([True, False], ["delete" in x["fix"] for x in gone])
        out = str(run("explain", "event a:b was not safe for net\nCouldn't start resource shop."))
        self.assertIn("RegisterNetEvent", out)
        self.assertIn("lines above", out)


class Examples(Temp):
    @needs("sim")
    def test_the_spec_in_the_debugging_guide_passes_against_the_events_guide(self):
        """The guides build on each other: the test one of them shows plays the shop of the other."""
        def code(topic, first):
            return next(b for b in re.findall(r"^```lua\n(.*?)^```", guides.guides()[topic]["body"], re.S | re.M) if b.startswith(first))
        res = self.resource("kiosk", {"server.lua": code("events", "-- server\nlocal STOCK"), "client.lua": code("events", "-- client\nRegisterNetEvent"),
                                      "tests/buy_spec.lua": code("debugging", "-- tests/buy_spec.lua")}, "server_script 'server.lua'\nclient_script 'client.lua'\n")
        out = run("test", res)
        self.assertEqual((1, 0), (out["passed"], out["failed"]), out)
        (res / "server.lua").write_text((res / "server.lua").read_text(encoding="utf-8").replace("count < 1 or", ""), encoding="utf-8")
        self.assertEqual(1, run("test", res, code=1)["failed"])


if __name__ == "__main__":
    unittest.main()
