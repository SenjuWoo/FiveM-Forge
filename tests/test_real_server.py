"""What a real server and a real game do and a kinder simulator would hide. Every case cost somebody an evening."""
import unittest

from support import run
from test_judge import Server

from fivemforge.resources import glob_regex

PAGE = "<html><head><link rel='stylesheet' href='https://cfx-nui-kit/kit.css'%s><script src='https://cfx-nui-kit/kit.js'></script></head><body></body></html>"


class RealServer(Server):
    def test_a_star_works_in_the_name_of_a_file_only(self):
        for pattern, name, found in (("apps/*/a.lua", "apps/bank/a.lua", False), ("apps/**/a.lua", "apps/bank/a.lua", True), ("apps/**/a.lua", "apps/a.lua", True),
                                     ("apps/**/a.lua", "apps/x/y/a.lua", True), ("web/**", "web/a/b.js", True), ("web/**/*", "web/b.js", True), ("web/*.js", "web/a/b.js", False),
                                     ("*/a.lua", "bank/a.lua", False), ("se?ver/a.lua", "server/a.lua", False), ("server/?.lua", "server/a.lua", True), ("web/**.js", "web/a/b.js", True)):
            with self.subTest(pattern=pattern, name=name):
                self.assertEqual(found, bool(glob_regex(pattern).match(name)))

    def test_a_star_in_a_folder_is_an_error_with_its_repair(self):
        self.resource("phone", {"apps/bank/server.lua": "print(1)"}, "server_script 'apps/*/server.lua'")
        rows = self.rows("MANIFEST-STAR")
        self.assertEqual([("error", "server_script 'apps/**/server.lua'")], [(f["level"], f["fix"]) for f in rows])
        self.assertEqual([], self.rules("MANIFEST-GLOB"))

    def test_a_borrowed_client_file_has_to_be_handed_out(self):
        self.resource("core", {"lib/bay.lua": "Bay = {}", "lib/task.lua": "Task = {}"}, "files { 'lib/task.lua' }")
        self.resource("job", {"client.lua": "print(Bay, Task)"}, "client_scripts { '@core/lib/bay.lua', '@core/lib/task.lua', 'client.lua' }")
        rows = [f for f in self.rows("MANIFEST-FILE") if f["resource"] == "job"]
        self.assertEqual(1, len(rows), rows)
        self.assertIn("does not give lib/bay.lua to players", rows[0]["message"])

    def test_a_page_with_files_of_another_resource(self):
        self.resource("kit", {"kit.css": "a{}", "kit.js": "1"}, "files { 'kit.css', 'kit.js' }")
        page = "ui_page 'web/index.html'\nfiles { 'web/index.html' }\n"
        self.resource("shop", {"web/index.html": PAGE % ""}, page)
        self.resource("bank", {"web/index.html": PAGE % ""}, page + "dependency 'kit'")
        self.resource("garage", {"web/index.html": PAGE % " onerror=\"setTimeout('location.reload()',1000)\""}, page)
        self.resource("welcome", {"web/index.html": PAGE % ""}, "loadscreen 'web/index.html'\nfiles { 'web/index.html' }\ndependency 'kit'")
        self.assertEqual({("shop", "warning"), ("welcome", "error")}, {(f["resource"], f["level"]) for f in self.rows("NUI-ORDER") if f["resource"] in ("shop", "bank", "welcome")})

    def test_a_pcall_that_comes_too_late(self):
        self.resource("job", {"client.lua": "local ok = pcall(exports.core.Open, 1)\nlocal fine = pcall(function() return exports.core:Open(1) end)\nprint(ok, fine)"}, "client_script 'client.lua'")
        self.assertEqual([1], [f["line"] for f in self.rows("PCALL-EARLY")])

    def test_a_reserved_word_after_as(self):
        """The database refuses it; a simulated one that takes it hides a page that never opens."""
        self.resource("book", {"server.lua": "print(1)", "tests/undo_spec.lua": """
describe('names', function()
    it('need backticks when they are words of the database', function()
        local sim = Sim.new { players = 0, resources = { 'oxmysql', 'book' } }
        local ask = function(text) return sim:eval('book', "return pcall(function() return exports.oxmysql:query_async('" .. text .. "', {}) end)") end
        expect((ask('SELECT 1 AS undo'))):is(false)
        expect((ask('SELECT 1 AS `undo`, CAST(1 AS CHAR) AS at'))):is(true)
    end)
end)
"""}, "server_script 'server.lua'\ndependency 'oxmysql'")
        out = run("test", self.dir / "book", code=0)
        self.assertEqual((1, 0), (out["passed"], out["failed"]), out)

    def test_an_entity_goes_after_its_event(self):
        """FXServer (OnCloneRemove, IsEntityValid): in entityRemoved the getters still know it, DoesEntityExist does not. Whoever saves there needs both."""
        self.resource("cars", {"server.lua": """
AddEventHandler('entityRemoved', function(entity)
    Gone = { exists = DoesEntityExist(entity), kind = GetEntityType(entity), plate = GetVehicleNumberPlateText(entity), listed = #GetAllVehicles() }
end)
""", "tests/gone_spec.lua": """
describe('a vehicle that goes', function()
    it('is still readable in the event and nowhere afterwards', function()
        local sim = Sim.new { players = 0, resources = { 'cars' } }
        sim:eval('cars', "Car = CreateVehicleServerSetter(joaat('adder'), 'automobile', 0.0, 0.0, 70.0, 0.0)")
        sim:advance(100)
        sim:eval('cars', 'Plate = GetVehicleNumberPlateText(Car) DeleteEntity(Car)')
        sim:advance(100)
        expect(sim:eval('cars', 'return Gone.exists')):is(false)
        expect(sim:eval('cars', 'return Gone.kind')):is(2)
        expect(sim:eval('cars', 'return #Plate > 0 and Gone.plate == Plate')):is(true)
        expect(sim:eval('cars', 'return Gone.listed')):is(0)
        expect((sim:eval('cars', 'return pcall(GetEntityType, Car)'))):is(false)
    end)
end)
"""}, "server_script 'server.lua'")
        out = run("test", self.dir / "cars", code=0)
        self.assertEqual((1, 0), (out["passed"], out["failed"]), out)



if __name__ == "__main__":
    unittest.main()
