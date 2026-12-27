"""OneSync visibility transitions in a real simulated server Lua state."""
from support import Temp, needs, run

SERVER = """
Changes = {}
function Listen()
    for _, name in ipairs({'playerEnteredScope', 'playerLeftScope'}) do
        AddEventHandler(name, function(data)
            assert(type(data.player) == 'string' and type(data['for']) == 'string')
            Changes[#Changes + 1] = name .. ':' .. data.player .. '>' .. data['for']
        end)
    end
end
Listen()
"""

SPEC = """
local function take(sim)
    return sim:eval('scopes', 'local rows = Changes Changes = {} table.sort(rows) return rows')
end

it('tracks both directions once at the XY boundary', function()
    local sim = Sim.new()
    local a = sim:join('A')
    local b = sim:join{ name = 'B', coords = vec3(425, 0, 72) }
    expect(#take(sim)):is(0)
    b:setCoords(424, 0, 1000):setCoords(100, 0, 0)
    expect(take(sim)):equals({'playerEnteredScope:1>2', 'playerEnteredScope:2>1'})
    a:setCoords(-325, 0, 72):setCoords(-325, 0, 72)
    expect(take(sim)):equals({'playerLeftScope:1>2', 'playerLeftScope:2>1'})
end)
"""


@needs("sim")
class ScopeTransitions(Temp):
    def test_transitions(self):
        folder = self.resource("scopes", {"server.lua": SERVER, "tests/visibility_spec.lua": SPEC})
        run("test", folder, code=0)
