"""What a script sets it can read back, what is out of reach stays unknown, and what nobody registered is offered to those who listen."""
import json
import re
import unittest

from support import ROOT, Temp, needs, run

from fivemforge import simnatives

SIM = ROOT / "src/fivemforge/sim"


class Names(unittest.TestCase):
    def test_every_native_with_behaviour_exists(self):
        table = json.loads(simnatives.sim_file().read_text(encoding="utf-8"))["natives"]
        for name in ("memory", "view"):
            text = (SIM / f"{name}.lua").read_text(encoding="utf-8")
            used = {*re.findall(r"\b[CSN]\.([A-Z]\w+)", text), *re.findall(r"\b((?:Get|Set|Is)[A-Z]\w+) = '", text), *re.findall(r"'(Is[A-Z]\w+)'", text)}
            self.assertGreater(len(used), 25)
            self.assertEqual([n for n in sorted(used) if n not in table], [])

    def test_a_client_alias_that_is_a_server_native_too(self):
        table = simnatives.sim_table()
        self.assertNotIn("c", table["natives"]["GetVehicleDashboardColour"])
        self.assertEqual(table["alias"]["GetVehicleDashboardColour"], "GetVehicleDashboardColor")


@needs("sim")
class Kept(Temp):
    def spec(self, body: str, client: str = "", server: str = "", **more) -> dict:
        res = self.resource("case", {"server.lua": server, "client.lua": client})
        self.write("case/tests/case_spec.lua", "local sim, p\nbefore_each(function() sim = Sim.new{} p = sim:join('A') end)\n"
                                               "local function on(code) return p:eval('case', code) end\n" + body)
        return run("test", res, "--full", **more)

    def test_what_was_set_is_read_back(self):
        out = self.spec("""
it('clothes and face', function()
  expect({ on("local ped = PlayerPedId() SetPedComponentVariation(ped, 11, 5, 2, 0) return GetPedDrawableVariation(ped, 11), GetPedTextureVariation(ped, 11), GetPedDrawableVariation(ped, 8)") }):equals({ 5, 2, 0 })
  expect({ on("local ped = PlayerPedId() SetPedPropIndex(ped, 0, 3, 1, true) local a = GetPedPropIndex(ped, 0) ClearPedProp(ped, 0) return a, GetPedPropIndex(ped, 0)") }):equals({ 3, -1 })
  expect({ on("local ped = PlayerPedId() SetPedHeadOverlay(ped, 2, 4, 0.5) SetPedHeadOverlayColor(ped, 2, 1, 7, 8) return GetPedHeadOverlayData(ped, 2)") }):equals({ 1, 4, 1, 7, 8, 0.5 })
end)
it('cameras', function()
  expect({ on("CAM = CreateCam('DEFAULT_SCRIPTED_CAMERA', true) SetCamCoord(CAM, 1.0, 2.0, 3.0) SetCamFov(CAM, 40.0) RenderScriptCams(true, false, 0, true, true) return GetCamCoord(CAM), GetCamFov(CAM), GetRenderingCam() == CAM") }):equals({ vector3(1.0, 2.0, 3.0), 40.0, true })
  expect(on("DestroyCam(CAM, false) return DoesCamExist(CAM)")):is(false)
end)
it('the clock runs, two seconds a minute', function()
  on("NetworkOverrideClockTime(13, 58, 0)")
  sim:advance(6000)
  expect({ on("return GetClockHours(), GetClockMinutes()") }):equals({ 14, 1 })
end)
it('doors, cars and screen effects', function()
  expect(on("AddDoorToSystem(77, `v_ilev_door`, 1.0, 1.0, 1.0, false, false, false) DoorSystemSetDoorState(77, 1, false, false) return DoorSystemGetDoorState(77)")):is(1)
  expect(on("return IsDoorRegisteredWithSystem(78)")):is(false)
  expect({ on("RequestModel(`sultan`) Wait(500) local car = CreateVehicle(`sultan`, 0.0, 0.0, 0.0, 0.0, true, false) SetVehicleDoorOpen(car, 4, false, false) SetVehicleExtra(car, 2, false) return GetVehicleDoorAngleRatio(car, 4), GetVehicleDoorAngleRatio(car, 5), IsVehicleExtraTurnedOn(car, 2)") }):equals({ 1.0, 0.0, 1 })
  expect(on("SetTimecycleModifier('spectator5') local a = GetTimecycleModifierIndex() ClearTimecycleModifier() return a ~= -1 and GetTimecycleModifierIndex() == -1")):is(true)
end)
""", code=0)
        self.assertNotIn("defaulted", out)

    def test_handling_is_known_after_it_was_set(self):
        out = self.spec("""
it('one car', function()
  on("RequestModel(`sultan`) Wait(500) CAR = CreateVehicle(`sultan`, 0.0, 0.0, 0.0, 0.0, true, false)")
  on("SetVehicleHandlingFloat(CAR, 'CHandlingData', 'fMass', 1500.0)")
  expect(on("return GetVehicleHandlingFloat(CAR, 'CHandlingData', 'fMass')")):is(1500.0)
  on("return GetVehicleHandlingFloat(CAR, 'CHandlingData', 'fDriveInertia')")
end)
""", code=0)
        self.assertEqual(["GetVehicleHandlingFloat"], out["defaulted"])

    def test_what_a_ped_is_doing(self):
        self.spec("""
it('by a script and by the spec', function()
  expect(on("SetPedToRagdoll(PlayerPedId(), 1000, 1000, 0, false, false, false) return IsPedRagdoll(PlayerPedId())")):is(1)
  sim:advance(1500)
  expect(on("return IsPedRagdoll(PlayerPedId())")):is(false)
  p:doing('swimming')
  expect(on("return IsPedSwimming(PlayerPedId())")):is(1)
  p:doing('swimming', false)
  expect(on("return IsPedSwimming(PlayerPedId())")):is(false)
  expect(pcall(p.doing, p, 'flying')):is(false)
end)
it('IsPedArmed asks by bits, and 0 asks for nothing', function()
  on("GiveWeaponToPed(PlayerPedId(), `WEAPON_KNIFE`, 1, false, true)")
  expect({ on("local ped = PlayerPedId() return IsPedArmed(ped, 0), IsPedArmed(ped, 4), IsPedArmed(ped, 1), IsPedArmed(ped, 7)") }):equals({ false, false, 1, 1 })
end)
""", code=0)

    def test_a_new_model_is_a_new_ped(self):
        self.spec("""
it('the old handle is dead', function()
  expect({ on("local old = PlayerPedId() SetPlayerModel(PlayerId(), `mp_f_freemode_01`) return DoesEntityExist(old), PlayerPedId() ~= old, IsPedMale(PlayerPedId())") }):equals({ false, true, false })
end)
""", code=0)

    def test_rays(self):
        self.spec("""
it('wait for the answer, and meet what stands in the way', function()
  sim:spawn('vehicle', 'sultan', vector3(0.0, 10.0, 72.0))
  expect({ on([[
    local ray, turns = StartShapeTestLosProbe(0.0, 0.0, 72.0, 0.0, 20.0, 72.0, 2, PlayerPedId(), 7), 0
    local state, hit, at, _, entity
    repeat state, hit, at, _, entity = GetShapeTestResult(ray) turns = turns + 1 Wait(0) until state ~= 1
    return state, hit, GetEntityType(entity), turns > 1, (GetShapeTestResult(ray))
  ]]) }):equals({ 2, 1, 2, true, 0 })
end)
it('sim:ray answers for the map', function()
  sim:ray(function(_, to) return { pos = to } end)
  expect({ on("return select(2, GetShapeTestResult(StartExpensiveSynchronousShapeTestLosProbe(0.0, 0.0, 80.0, 0.0, 0.0, 70.0, 1, 0, 7)))") }):equals({ 1, vector3(0.0, 0.0, 70.0), vector3(0.0, 0.0, 1.0), 0 })
end)
it('the ground is known only where the map is loaded', function()
  expect(on("return GetGroundZFor_3dCoord(5000.0, 5000.0, 50.0, false)")):is(false)
  expect((on("RequestCollisionAtCoord(5000.0, 5000.0, 50.0) Wait(500) return GetGroundZFor_3dCoord(5000.0, 5000.0, 50.0, false)"))):is(1)
end)
""", code=0)

    def test_the_game_clears_the_screen_when_a_resource_stops(self):
        self.spec("""
it('blips and cameras go', function()
  expect(p:blips()):count(1)
  sim:stop('case')
  expect(p:blips()):count(0)
end)
""", "AddBlipForCoord(1.0, 1.0, 1.0)", code=0)

    def test_state_reaches_only_who_is_near(self):
        self.spec("""
it('far, near, and far again', function()
  local q = sim:join('B')
  q:setCoords(5000.0, 5000.0, 10.0)
  p:state('job', 'police')
  sim:advance(500)
  local ask = 'return Player(' .. p.id .. ').state.job'
  expect(q:eval('case', ask)):is(nil)
  q:setCoords(0.0, 0.0, 72.0)
  sim:advance(500)
  expect(q:eval('case', ask)):is('police')
  q:setCoords(5000.0, 5000.0, 10.0)
  expect(q:eval('case', ask)):is(nil)
  expect(on('return LocalPlayer.state.job')):is('police')
end)
""", code=0)

    def test_what_nobody_registered(self):
        out = self.spec("""
it('console, chat and command', function()
  sim:console('nosuch 1 2')
  p:command('/nothing here')
  p:say('hello')
  expect(sim:log('rcon nosuch 2')):count(1)
  expect(sim:log('typed 1 nothing here')):count(1)
  expect(sim:log('said 1 A hello')):count(1)
end)
""", server="""
AddEventHandler('rconCommand', function(name, args) print('rcon ' .. name .. ' ' .. #args) CancelEvent() end)
AddEventHandler('__cfx_internal:commandFallback', function(line) print('typed ' .. source .. ' ' .. line) CancelEvent() end)
AddEventHandler('chatMessage', function(id, name, text) print('said ' .. id .. ' ' .. name .. ' ' .. text) end)
""", code=0)
        self.assertNotIn("unhandled", out)

    def test_a_hit_an_explosion_and_a_restart(self):
        self.spec("""
it('the server may refuse, and everybody hears of it', function()
  local q = sim:join('B')
  expect(p:damage(q, 'WEAPON_PISTOL', 30)):is(true)
  expect(q:entity().health):is(170)
  expect(sim:log('hit string 30')):count(1)
  expect(sim:log('felt 0')):count(2)
  expect(p:damage(q, 'WEAPON_PISTOL', 500)):is(false)
  expect(p:explode()):is(true)
  sim:scheduledRestart(60)
  sim:scheduledRestart(0)
  expect(sim:log('boom 2')):count(1)
  expect(sim:log('restart in 60')):count(1)
  expect(sim:log('down')):count(1)
end)
""", "AddEventHandler('gameEventTriggered', function(name, args) if name == 'CEventNetworkEntityDamage' then print('felt ' .. args[6]) end end)", """
AddEventHandler('weaponDamageEvent', function(sender, data) print('hit ' .. type(sender) .. ' ' .. data.weaponDamage) if data.weaponDamage > 200 then CancelEvent() end end)
AddEventHandler('explosionEvent', function(_, data) print('boom ' .. data.explosionType) end)
AddEventHandler('txAdmin:events:scheduledRestart', function(data) print('restart in ' .. data.secondsRemaining) end)
AddEventHandler('txAdmin:events:serverShuttingDown', function() print('down') end)
""", code=0)

    def test_the_dead_know_who_it_was(self):
        self.spec("""
it('until they stand up again', function()
  local killer = sim:join('Kim')
  killer:damage(p, 'WEAPON_KNIFE', 150)
  expect(on("local killer, weapon = NetworkGetEntityKillerOfPlayer(PlayerId()) return NetworkGetPlayerIndexFromPed(killer) == GetPlayerFromServerId(2) and weapon == joaat('WEAPON_KNIFE')")):is(true)
  expect(on("return GetPedCauseOfDeath(PlayerPedId()) == joaat('WEAPON_KNIFE')")):is(true)
  on("NetworkResurrectLocalPlayer(1.0, 2.0, 70.0, 0.0, true, false)")
  expect(on("return GetPedSourceOfDeath(PlayerPedId())")):is(0)
  expect(on("return (NetworkGetEntityKillerOfPlayer(PlayerId()))")):is(-1)
end)
""", code=0)

    def test_a_native_the_forge_does_not_know(self):
        out = self.spec("""
it('the spec answers for it', function()
  sim:mock('GetSomethingNew', function(n) return n + 1 end)
  expect(on("return GetSomethingNew(4)")):is(5)
end)
""", code=0)
        self.assertIn("GetSomethingNew is no native the forge knows", out["warnings"][0])


if __name__ == "__main__":
    unittest.main()
