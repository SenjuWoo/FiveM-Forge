"""`native "<what I want to do>"`: the list of wishes, and questions in other words than the list has."""
import unittest

from support import run

from fivemforge import natives, nativewishes

# Questions as people type them; none of them stands in the list. One of the natives named must be among the first three answers.
ASKED = """
push player | ApplyForceToEntity
how do i push somebody back when he is hit | ApplyForceToEntity
create a rope | AddRope
tie two cars together with a rope | AddRope
open web page as texture | CreateDui
put a youtube video on a tv | CreateDui
checkpoint for a race | CreateCheckpoint
screen effect when drunk | AnimpostfxPlay
npc looks at player | TaskLookAtEntity
attach prop to hand | AttachEntityToEntity
zoom camera | SetCamFov
npc attacks player | TaskCombatPed
npc drives to coords | TaskVehicleDriveToCoord
make player invisible | SetEntityVisible
create explosion | AddExplosion
get ground height | GetGroundZFor_3dCoord
play a cutscene | StartCutscene
thermal vision | SetSeethrough
teleport player | SetEntityCoords
freeze player | FreezeEntityPosition
heal player | SetEntityHealth
revive player | NetworkResurrectLocalPlayer
is player dead | IsEntityDead
player cannot die godmode | SetEntityInvincible
unlimited stamina | RestorePlayerStamina
make players run faster | SetRunSprintMultiplierForPlayer
change walking style | SetPedMovementClipset
cuff a player | SetEnableHandcuffs
play a dance animation | TaskPlayAnim
stop animation | ClearPedTasks
spawn car | CreateVehicle
spawn npc | CreatePed
spawn prop | CreateObject
delete vehicle | DeleteEntity
closest car | GetClosestVehicle GetGamePool
get all peds | GetGamePool
raycast from camera | StartShapeTestLosProbe
3d text above a head | GetScreenCoordFromWorldCoord SetDrawOrigin
draw marker on ground | DrawMarker
show image on screen | DrawSprite
black screen fade | DoScreenFadeOut
camera shake | ShakeGameplayCam
security cam | CreateCamWithParams
world is blurry when my camera is far away | SetFocusPosAndVel
force first person | SetFollowPedCamViewMode
add blip to map | AddBlipForCoord
blip on a moving vehicle | AddBlipForEntity
radius circle on map | AddBlipForRadius
gps route | SetBlipRoute
hide minimap | DisplayRadar
get street name | GetStreetNameAtCoord
speed of vehicle | GetEntitySpeed
limit top speed of a car | SetVehicleMaxSpeed SetEntityMaxSpeed
change handling live | SetVehicleHandlingFloat
turn engine off | SetVehicleEngineOn
get fuel | GetVehicleFuelLevel
fix car | SetVehicleFixed
clean the car | SetVehicleDirtLevel
lock car doors | SetVehicleDoorsLocked
open trunk | SetVehicleDoorOpen
pop a tire | SetVehicleTyreBurst
change license plate | SetVehicleNumberPlateText
paint car rgb | SetVehicleCustomPrimaryColour SetVehicleColours
neon lights | SetVehicleNeonLightEnabled
turn signals | SetVehicleIndicatorLights
mute the siren | SetVehicleSiren SetVehicleHasMutedSirens
put player in vehicle | SetPedIntoVehicle
kick somebody out of a car | TaskLeaveVehicle
who is the driver | GetPedInVehicleSeat
flip car over again | IsVehicleStuckOnRoof SetVehicleOnGroundProperly
rpm of the engine | GetVehicleCurrentRpm
attach trailer to truck | AttachVehicleToTrailer
does the model exist | IsModelInCdimage
prop size | GetModelDimensions
give gun to player | GiveWeaponToPed
remove all weapons | RemoveAllPedWeapons
what weapon is in the hand of a player | GetSelectedPedWeapon AttachEntityToEntity
infinite ammo | SetPedInfiniteAmmo
add a silencer | GiveWeaponComponentToPed
reduce recoil | SetWeaponRecoilShakeAmplitude
disable shooting | DisablePlayerFiring
is player shooting | IsPedShooting
set something on fire | StartScriptFire
turn off wanted level | SetMaxWantedLevel
less traffic | SetVehicleDensityMultiplierThisFrame SetPedDensityMultiplierThisFrame
change clothes | SetPedComponentVariation
put on a hat | SetPedPropIndex
hair color | SetPedHairTint
change player model | SetPlayerModel
remove blood | ClearPedBloodDamage
change time of day | NetworkOverrideClockTime
make it rain | SetWeatherTypeNowPersist
blackout in the city | SetArtificialLightsState
particle effects | RequestNamedPtfxAsset
sound at a position | PlaySoundFromCoord
load an ipl | RequestIpl
lock a door | AddDoorToSystem SetVehicleDoorsLocked
hide a map prop | CreateModelHide
rotate a prop | SetEntityRotation
turn off collision | SetEntityCollision
outline an object | SetEntityDrawOutline
detect key press | IsControlJustPressed
disable a key | DisableControlAction
let players rebind a key | RegisterKeyMapping
show mouse cursor | SetNuiFocus
is somebody talking on the microphone | NetworkIsPlayerTalking
dimension for one player | SetPlayerRoutingBucket
kick player from server | DropPlayer
check if player is admin | IsPlayerAceAllowed
get discord id of player | GetPlayerIdentifierByType
save data without database | SetResourceKvp
slow motion | SetTimeScale
""".strip().splitlines()


class Wishes(unittest.TestCase):
    def test_every_native_of_the_list_exists(self):
        by = natives.index()["by_lua"]
        self.assertEqual([n for _, names in nativewishes.entries() for n in names if n not in by], [])
        self.assertGreaterEqual(len(nativewishes.entries()), 250)

    def test_every_wish_of_the_list_leads_to_its_own_natives(self):
        lines = [x.split(" | ") for x in (nativewishes.KNOWLEDGE / "native-wishes.txt").read_text(encoding="utf-8").splitlines() if " | " in x and x[0] != "#"]
        lost = [w.strip() for wishes, names in lines for w in wishes.split(";") if names.split()[0] not in nativewishes.find(w)[:8]]
        self.assertEqual(lost, [])

    def test_questions_in_other_words(self):
        lost = []
        for line in ASKED:
            question, wanted = line.split(" | ")
            first = [r["l"] for r in natives.search(question)[:3]]
            if not set(first) & set(wanted.split()):
                lost.append(f"{question}: {first}")
        self.assertLessEqual(len(lost), 4, "\n".join(lost))

    def test_no_wish_no_guess(self):
        for text in ("database query", "bake a cake", "SetEntityCoordsNoOffset", "quantum"):
            self.assertEqual(nativewishes.find(text), [], text)

    def test_the_command(self):
        out = run("native", "push", "a", "player", code=0)
        self.assertEqual(out["natives"][0]["name"], "ApplyForceToEntity")


if __name__ == "__main__":
    unittest.main()
