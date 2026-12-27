"""Run the generated client helper in CfxLua, observing the native arguments."""
from support import ROOT, Temp, needs, run


CLIENT = """local apply = assert(load(LoadResourceFile(GetCurrentResourceName(), 'apply.lua'), '@apply.lua', 't'))()
function Try(look)
    CreateThread(function()
        Ok, Why = apply(PlayerPedId(), json.decode(json.encode(look)))
    end)
end
"""

SPEC = """
local sim, player
before_each(function()
    sim = Sim.new()
    player = sim:join('Tester')
    sim:mock('GetEntityModel', joaat('mp_f_freemode_01'), 'client')
    sim:mock('GetNumberOfPedCollectionDrawableVariations', 10)
    sim:mock('GetNumberOfPedCollectionTextureVariations', 3)
    sim:mock('GetNumberOfPedCollectionPropDrawableVariations', 5)
    sim:mock('GetNumberOfPedCollectionPropTextureVariations', 2)
end)

local function try(look)
    player:eval('look', 'Try(...)', look)
    sim:advance(6000)
    return player:eval('look', 'return Ok, Why')
end

it('uses the local index, leaving other props and tattoos untouched', function()
    local clothes = sim:watch('SetPedCollectionComponentVariation')
    local props = sim:watch('SetPedCollectionPropIndex')
    local clearProp = sim:watch('ClearPedProp')
    local clearInk = sim:watch('ClearPedDecorations')
    local ok = try({
        model = 'mp_f_freemode_01',
        components = { { component_id = 11, collection = 'pack', localIndex = 8, texture = 2, drawable = 0, collectionDrawable = 0 } },
        props = { { prop_id = 1, collection = '', localIndex = 4, texture = 1, drawable = 0, collectionDrawable = 0 } },
    })
    expect(ok):is(true)
    expect({ table.unpack(clothes[1].args, 2) }):equals({ 11, 'pack', 8, 2, 0 })
    expect({ table.unpack(props[1].args, 2) }):equals({ 1, '', 4, 1, true })
    expect(#clearProp):is(0)
    expect(#clearInk):is(0)
end)

it('rejects the wrong model and missing pieces before changing the ped', function()
    local clothes = sim:watch('SetPedCollectionComponentVariation')
    local ok, why = try({ model = 'mp_m_freemode_01' })
    expect(ok):is(false)
    expect(type(why)):is('string')
    ok, why = try({
        model = 'mp_f_freemode_01',
        components = { { component_id = 11, collection = '', localIndex = 4, texture = 0 } },
        props = { { prop_id = 1, collection = 'pack', localIndex = 5, texture = 0 } },
    })
    expect(ok):is(false)
    expect(why:find('pack') ~= nil):is(true)
    ok, why = try({
        model = 'mp_f_freemode_01',
        components = { { component_id = 11, collection = 'coat', localIndex = 4, texture = 3 } },
    })
    expect(ok):is(false)
    expect(why:find('texture 3') ~= nil):is(true)
    expect(#clothes):is(0)
end)

local blend = {
    shapeFirst = 21, shapeSecond = 3, shapeThird = 2, skinFirst = 7, skinSecond = 1, skinThird = 4,
    shapeMix = 0.5, skinMix = 0.25, thirdMix = 0,
}

it('waits for the blend before applying the custom head, features, hair and decorations', function()
    local heads = sim:watch('SetPedHeadBlendData')
    local clothes = sim:watch('SetPedCollectionComponentVariation')
    local features = sim:watch('SetPedFaceFeature')
    local tint = sim:watch('SetPedHairTint')
    local clear = sim:watch('ClearPedDecorations')
    local ink = sim:watch('AddPedDecorationFromHashes')
    local checks = 0
    sim:mock('HasPedHeadBlendFinished', function()
        checks = checks + 1
        return checks == 3
    end)
    local ok = try({
        model = 'mp_f_freemode_01', headBlend = blend,
        components = {
            { component_id = 0, collection = 'headpack', localIndex = 1, texture = 2 },
            { component_id = 2, collection = 'hairpack', localIndex = 3, texture = 1 },
        },
        hair = { collection = 'hairpack', localIndex = 3, texture = 1, style = 0, color = 6, highlight = 11 },
        faceFeatures = { noseWidth = -0.5, neckThickness = 1 },
        tattoos = { { collection = 'inkpack', overlay = 'ink01' } },
    })
    expect(ok):is(true)
    expect(checks):is(3)
    expect({ table.unpack(heads[1].args, 2) }):equals({ 21, 3, 2, 7, 1, 4, 0.5, 0.25, 0, false })
    expect(#clothes):is(2)
    expect({ table.unpack(clothes[1].args, 2) }):equals({ 0, 'headpack', 1, 2, 0 })
    expect({ table.unpack(clothes[2].args, 2) }):equals({ 2, 'hairpack', 3, 1, 0 })
    expect({ table.unpack(features[1].args, 2) }):equals({ 0, -0.5 })
    expect({ table.unpack(features[2].args, 2) }):equals({ 19, 1 })
    expect({ table.unpack(tint[1].args, 2) }):equals({ 6, 11 })
    expect(#clear):is(1)
    expect({ table.unpack(ink[1].args, 2) }):equals({ joaat('inkpack'), joaat('ink01') })
end)

it('stops when the head blend never finishes', function()
    sim:mock('HasPedHeadBlendFinished', false)
    local clear = sim:watch('ClearPedDecorations')
    local ok, why = try({ model = 'mp_f_freemode_01', headBlend = blend, tattoos = {} })
    expect(ok):is(false)
    expect(why):is('head blend timed out')
    expect(#clear):is(0)
end)

it('clears an explicit prop and an empty list of tattoos', function()
    local clear = sim:watch('ClearPedDecorations')
    local props = sim:watch('ClearPedProp')
    local ok = try({ model = 'mp_f_freemode_01', props = { { prop_id = 6, localIndex = -1 } }, tattoos = {} })
    expect(ok):is(true)
    expect(#clear):is(1)
    expect(#props):is(1)
    expect(props[1].args[2]):is(6)
end)
"""


@needs("sim")
class ApplyLook(Temp):
    def test_client(self):
        source = (ROOT / "src/fivemforge/clothing/apply.lua").read_text(encoding="utf-8")
        folder = self.resource("look", {"apply.lua": source, "client.lua": CLIENT,
                                        "tests/look_spec.lua": SPEC}, "file 'apply.lua'")
        self.assertEqual(run("test", folder, code=0)["passed"], 5)
        run("check", folder, code=0)
