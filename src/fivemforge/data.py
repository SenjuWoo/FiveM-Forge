"""Game and platform tables: which there are, where a table is loaded from, how it is searched, flags and hashes both ways.

Three kinds, one interface (`table(name)`):
    knowledge/data/<name>.json      shipped: our own tables, facts of the FiveM docs, bob74_ipl
    <home>/data/tables/<name>       downloaded on first use from the pinned source in data_sources.py
    enums inside the native docs    read from the native table, e.g. eVehicleModType is `vehicle-mods`
"""
from __future__ import annotations

import difflib
import functools
import gzip
import json
import math
import re
from collections import namedtuple

from . import data_sources, natives
from .data_words import CALLED, LIKE, PREFIX, SAME
from .util import ForgeError, load_json, signed32

GROUPS = {
    "vehicles": "Vehicles",
    "people": "Peds, clothing and animation",
    "weapons": "Weapons and damage",
    "world": "Places, interiors, props and map files",
    "effects": "Sound, particles and screen",
    "interface": "Blips, markers, keys and text",
    "platform": "FiveM, events and tasks",
}


# One table of the catalog: `brief` names the columns a list shows, `radix` says how flag values are written.
Entry = namedtuple("Entry", "name group title aliases brief enum radix note", defaults=("", (), "", 10, ""))


class Table:
    """One that was loaded, with its rows."""

    def __init__(self, name: str, title: str, columns: list, rows: list, source: str = "", build: str = "", note: str = "",
                 entry: Entry | None = None, downloaded: bool = False):
        self.name, self.title, self.columns, self.rows = name, title, columns, rows
        self.source, self.build, self.note, self.entry, self.downloaded = source, build, note, entry, downloaded


CATALOG = {
    e.name: e
    for e in (
        Entry(
            "vehicles",
            "vehicles",
            "every vehicle: name, label, class, seats, top speed, handling, kits, flags, bones",
            "cars car vehicle-models",
            ("name", "label", "make", "class", "seats", "est_top_speed_kmh", "build"),
        ),
        Entry("vehicle-classes", "vehicles", "ids of GetVehicleClass", "classes"),
        Entry("vehicle-types", "vehicles", "types for CreateVehicleServerSetter", "server-setter-types"),
        Entry("vehicle-colours", "vehicles", "paint ids", "vehicle-colors paints car-colours car-colors paint-colours colours colors"),
        Entry("paint-types", "vehicles", "paint types of SetVehicleModColor_1"),
        Entry(
            "xenon-colours",
            "vehicles",
            "headlight colour ids of SetVehicleXenonLightsColor",
            "xenon-colors headlight-colours",
            enum="eHeadlightColors",
        ),
        Entry("vehicle-flags", "vehicles", "flags of vehicles.meta"),
        Entry("vehicle-mods", "vehicles", "mod types of SetVehicleMod", "vehicle-mod-types mod-types mods tuning", enum="eVehicleModType"),
        Entry("vehicle-slots", "vehicles", "tuning parts: menu, bone, collision bone, what they hide", "tuning-slots mod-slots part-slots spoiler-slots",
              ("id", "slot", "label", "bone", "hides", "where")),
        Entry("vehicle-bones", "vehicles", "bones of vehicle models by type: name, how many of the game have it, what it is for", "car-bones wheel-bones"),
        Entry("vehicle-shaders", "vehicles", "materials of vehicle models: textures, what each is for", "car-shaders vehicle-materials car-materials"),
        Entry("vehicle-paint-layers", "vehicles", "paint layers of a material: which colour of the vehicle it takes", "paint-layers car-paint-layers matDiffuseColor"),
        Entry("vehicle-lamps", "vehicles", "lamp numbers in the vertex colour of vehicle_lightsemissive", "light-ids lamp-ids lamps vehicle-light-ids"),
        Entry("vehicle-dials", "vehicles", "styles of the instrument panel: dashboardType and its texture", "dials dashboards gauges speedometers"),
        Entry("mod-kits", "vehicles", "vanilla mod kits: id, name, parts per mod type (large)", "modkits kits"),
        Entry("wheel-types", "vehicles", "wheel categories of SetVehicleWheelType", "wheels", enum="eVehicleWheelType"),
        Entry("window-tints", "vehicles", "ids of SetVehicleWindowTint", "tints", enum="WindowTints"),
        Entry("plates", "vehicles", "ids of SetVehicleNumberPlateTextIndex", "plate-types number-plates", enum="eVehiclePlateIndicies"),
        Entry("lock-states", "vehicles", "ids of SetVehicleDoorsLocked", "door-locks vehicle-locks lock-status", enum="eVehicleLockState"),
        Entry("vehicle-doors", "vehicles", "door indices", "doors car-doors", enum="eDoorId"),
        Entry("vehicle-seats", "vehicles", "seat indices", "seats", enum="eSeatPosition"),
        Entry("vehicle-windows", "vehicles", "window indices", "windows", enum="eWindowId"),
        Entry("vehicle-tyres", "vehicles", "wheel indices of the tyre natives", "tyres tires", enum="eVehicleWheels"),
        Entry(
            "driving-flags",
            "vehicles",
            "driving style flags of the drive tasks",
            "driving-styles driving-style drive-flags",
            enum="eVehicleDrivingFlags",
        ),
        Entry("vehicle-missions", "vehicles", "missions of TaskVehicleMission", "", enum="eVehicleMissionType"),
        Entry("temp-actions", "vehicles", "actions of TaskVehicleTempAction", "", enum="eTempAction"),
        Entry(
            "handling",
            "vehicles",
            "stock handling values of every handling id",
            "handling-meta handlings",
            ("name", "vehicles", "fMass", "fInitialDriveForce", "fInitialDriveMaxFlatVel", "fTractionCurveMax"),
        ),
        Entry(
            "handling-flags", "vehicles", "strModelFlags, strHandlingFlags, strDamageFlags, strAdvancedFlags", "model-flags advanced-flags", radix=16
        ),
        Entry("garages", "vehicles", "vanilla garages with coordinates"),
        Entry(
            "peds",
            "people",
            "every ped model: label, group, voice, walk",
            "ped-models npcs characters skins",
            ("name", "label", "group", "ped_type", "build"),
        ),
        Entry("ped-components", "people", "component slots 0 to 11", "components clothing-slots drawables"),
        Entry("ped-props", "people", "prop slots: hats, glasses, watches", "prop-slots anchors"),
        Entry("clothing", "people", "vanilla freemode drawables: component, number, collection, textures (large)", "clothes outfits"),
        Entry("head-overlays", "people", "ids of SetPedHeadOverlay: beard, makeup, ageing", "overlays makeup facial-hair"),
        Entry("face-features", "people", "ids of SetPedFaceFeature", "face"),
        Entry("hair-colours", "people", "hair colour ids", "hair-colors hair"),
        Entry("tattoos", "people", "vanilla tattoos and hair fades: collection and name", "decorations ped-decorations"),
        Entry("decoration-zones", "people", "zones of tattoos", "tattoo-zones"),
        Entry("bones", "people", "ped bone ids", "ped-bones boneids", enum="ePedBoneId"),
        Entry("anims", "people", "animation dictionaries and clips (large)", "animations anim animation emotes dicts"),
        Entry("anim-flags", "people", "flags of TaskPlayAnim", "animation-flags", enum="eScriptedAnimFlags"),
        Entry("scenarios", "people", "names for TaskStartScenarioInPlace", "scenario"),
        Entry("walk-styles", "people", "clip sets for SetPedMovementClipset", "walks movement-clipsets clipsets walkstyles"),
        Entry("ped-config-flags", "people", "flags of SetPedConfigFlag (an id, not a bit)", "config-flags", enum="ePedConfigFlags"),
        Entry("ped-types", "people", "ids of CreatePed's first argument", "", enum="ePedType"),
        Entry("ped-component-flags", "people", "flags of a clothing component in the ymt", "ped-comp-flags", enum="ePedCompFlags"),
        Entry("combat-attributes", "people", "ids of SetPedCombatAttributes", "", enum="eCombatAttribute"),
        Entry("speeches", "people", "voices and their lines for PlayPedAmbientSpeechWithVoiceNative (large)", "speech voices"),
        Entry("speech-params", "people", "volume and range words of the speech natives"),
        Entry("damage-packs", "people", "names for ApplyPedDamagePack", "blood"),
        Entry(
            "weapons",
            "weapons",
            "every weapon: label, group, ammo, model, components",
            "guns weapon gun",
            ("name", "label", "group", "ammo", "damage_type", "build"),
        ),
        Entry(
            "weapon-components",
            "weapons",
            "attachments and the weapons that take them",
            "attachments weapon-attachments",
            ("name", "label", "weapons"),
        ),
        Entry("weapon-tints", "weapons", "tint ids per weapon"),
        Entry("ammo", "weapons", "ammo types and their weapons", "ammo-types"),
        Entry("explosions", "weapons", "ids of AddExplosion and explosionEvent", "explosion-types explosion", enum="eExplosionTag"),
        Entry("firing-patterns", "weapons", "hashes of SetPedFiringPattern", "", enum="eFiringPatternHashes"),
        Entry("pickups", "weapons", "pickup names and hashes", "pickup"),
        Entry(
            "interiors",
            "world",
            "interiors: coordinates, interior id, IPLs, entity sets, bob74_ipl export",
            "interior apartments",
            ("place", "x", "y", "z", "interior_ids", "bob74_export"),
        ),
        Entry("entity-sets", "world", "entity sets and the interior they belong to", "entitysets interior-props"),
        Entry("mlos", "world", "every vanilla MLO instance: interior id and position", "mlo mlo-interiors"),
        Entry("ipls", "world", "map parts for RequestIpl with position", "ipl imaps"),
        Entry("zones", "world", "map zones of GetNameOfZone", "zone areas districts"),
        Entry(
            "places", "world", "position of every ATM, fuel pump, vending machine, bin, seat, camera ... (large)", "atms atm world-objects locations positions spots"
        ),
        Entry("props", "world", "object models", "objects prop object-models"),
        Entry("collision-materials", "world", "material ids of a ybn and hashes of the shape test natives", "materials ground-materials"),
        Entry("material-flags", "world", "flags of a collision material"),
        Entry("collision-flags", "world", "what a collision is and what it collides with", "composite-flags"),
        Entry("collision-presets", "world", "the usual collision flag pairs"),
        Entry("archetype-flags", "world", "archetype flags of a ytyp", "ytyp-flags"),
        Entry("special-attributes", "world", "specialAttribute of an archetype: doors, ladders, lights", "door-types"),
        Entry("entity-flags", "world", "entity flags of a ymap or MLO"),
        Entry("room-flags", "world", "room flags of an MLO"),
        Entry("portal-flags", "world", "portal flags of an MLO"),
        Entry("mlo-flags", "world", "mloFlags of an MLO archetype"),
        Entry("mlo-instance-flags", "world", "MLOInstflags in a ymap"),
        Entry("ymap-flags", "world", "flags of a ymap"),
        Entry("ymap-content-flags", "world", "contentFlags of a ymap", "content-flags"),
        Entry("time-flags", "world", "timeFlags of a timed archetype: visible hours"),
        Entry("car-generator-flags", "world", "flags of a car generator", "cargen-flags"),
        Entry("lod-levels", "world", "lodLevel values", "lod"),
        Entry("door-states", "world", "states of DoorSystemSetDoorState"),
        Entry("shaders", "world", "game shaders"),
        Entry("scenario-groups", "world", "names for SetScenarioGroupEnabled"),
        Entry("sounds", "effects", "name and set for PlaySoundFrontend and PlaySoundFromEntity", "sound sound-names"),
        Entry("particles", "effects", "particle dictionaries and effects", "ptfx particle particle-effects"),
        Entry("screen-effects", "effects", "names for AnimpostfxPlay", "post-fx postfx animpostfx"),
        Entry("timecycles", "effects", "names for SetTimecycleModifier", "timecycle timecycle-modifiers"),
        Entry("timecycle-vars", "effects", "variables of timecycle XMLs and SetTimecycleModifierVar", "timecycle-variables tc-vars postfx-vars shading-vars"),
        Entry("visualsettings", "effects", "keys and stock defaults from visualsettings.dat for SetVisualSettingFloat", "visual-settings visualsettings-dat"),
        Entry("camera-shakes", "effects", "names for ShakeGameplayCam", "cam-shakes"),
        Entry("radio-stations", "effects", "radio station ids and names", "radio radios"),
        Entry("audio-scenes", "effects", "names for StartAudioScene"),
        Entry("audio-flags", "effects", "names for SetAudioFlag"),
        Entry("audio-banks", "effects", "names for RequestScriptAudioBank"),
        Entry("music-events", "effects", "names for TriggerMusicEvent"),
        Entry("alarms", "effects", "names for StartAlarm"),
        Entry("cutscenes", "effects", "names for RequestCutscene"),
        Entry("blips", "interface", "blip sprites", "blip sprites blip-sprites icons"),
        Entry("blip-colours", "interface", "blip colour ids", "blip-colors"),
        Entry("blip-display", "interface", "values of SetBlipDisplay", "blip-displays"),
        Entry("markers", "interface", "marker types of DrawMarker", "marker marker-types"),
        Entry("checkpoints", "interface", "checkpoint types of CreateCheckpoint", "checkpoint checkpoint-types"),
        Entry("checkpoint-numbers", "interface", "the `reserved` argument for checkpoint types 42 to 44"),
        Entry("controls", "interface", "control ids, names, default key and pad button", "control keys buttons inputs"),
        Entry("key-mapper", "interface", "mappers and key ids for RegisterKeyMapping", "keymapping key-mapping mapper-ids keybinds"),
        Entry("hud-colours", "interface", "HUD colour ids", "hud-colors"),
        Entry("text-format", "interface", "codes such as ~r~ in game text", "text-codes text-colours text-colors"),
        Entry("fonts", "interface", "ids of SetTextFont", "text-fonts", enum="eTextFonts"),
        Entry("instructional-buttons", "interface", "button flags of the warning screen", "warning-buttons", enum="eInstructionalButtonTypes"),
        Entry("scaleforms", "interface", "methods of the game's scaleform movies and their values", "scaleform movies gfx scaleform-methods"),
        Entry("gamer-tags", "interface", "parts of a gamer tag", "head-tags"),
        Entry("cursors", "interface", "ids of SetMouseCursorStyle", "", enum="eMousePointerStyle"),
        Entry("events", "platform", "built-in events: side, arguments, cancellable", "event core-events"),
        Entry("runtime-functions", "platform", "FiveM's own Lua functions", "runtime lua-functions"),
        Entry("manifest-keys", "platform", "every key of fxmanifest.lua", "manifest fxmanifest"),
        Entry("data-files", "platform", "data_file types", "data_file data-file datafiles data-file-types"),
        Entry("game-builds", "platform", "sv_enforceGameBuild values", "builds gamebuilds dlc"),
        Entry("platform-rules", "platform", "what the licence and the mod guidelines allow and forbid: money, chance, brands, music, names, escrow, with clause, date, link",
              "policy pla rules-of-the-platform terms-of-service mod-guidelines tos licence-rules", ("id", "topic", "rule", "clause", "document_date", "link")),
        Entry("enhanced-breaks", "platform", "what works on Legacy and not on GTA V Enhanced today, with the way around it, who saw it, when, link",
              "enhanced-state enhanced-bugs enhanced-problems broken-on-enhanced", ("id", "area", "breaks", "do", "state", "link")),
        Entry("proven", "platform", "which kinds of assets of the forge were seen working in the real game, by date and build",
              "proof golden-results", ("kind", "edition", "date", "build", "forge")),
        Entry("pools", "platform", "increase_pool_size names and their limits", "pool-sizes pool-size"),
        Entry("languages", "platform", "ids of GetCurrentLanguage", "locales language locale"),
        Entry("task-types", "platform", "ids of GetIsTaskActive", "tasks"),
        Entry("script-tasks", "platform", "hashes of GetScriptTaskStatus"),
        Entry("net-game-events", "platform", "ids and names for block_net_game_event", "net-events"),
        Entry("game-events", "platform", "names seen in gameEventTriggered", "cevents"),
        Entry("entity-types", "platform", "results of GetNetTypeFromEntity", "net-types", enum="eNetObjEntityType"),
        Entry("orphan-modes", "platform", "values of SetEntityOrphanMode", "", enum="EntityOrphanMode"),
        Entry("population-types", "platform", "results of GetEntityPopulationType", "", enum="ePopulationType"),
        Entry("shape-test-flags", "platform", "what a shape test hits", "raycast-flags trace-flags", enum="eTraceFlags"),
        Entry("rotation-orders", "platform", "rotation order argument", "", enum="eRotationOrder"),
    )
}


def _described_by_file() -> None:
    """A shipped table whose file has a "title" describes itself: a new one needs no line above. Only the start of the file is read."""
    for p in sorted(data_sources.SHIPPED.glob("*-*.json")):
        if p.stem not in CATALOG:
            with p.open(encoding="utf-8") as f:
                about = dict(re.findall(r'"(title|group|aliases)": "([^"]*)"', f.read(700)))
            if "title" in about:
                CATALOG[p.stem] = Entry(p.stem, about.get("group", "world"), about["title"], about.get("aliases", ""))


_described_by_file()

# How a value of the table is used; tests check every call against the native table.


def _described_by_file() -> None:
    """A shipped table whose file has a "title" describes itself: a new one needs no line above. Only the start of the file is read."""
    for p in sorted(data_sources.SHIPPED.glob("*-*.json")):
        if p.stem not in CATALOG:
            with p.open(encoding="utf-8") as f:
                about = dict(re.findall(r'"(title|group|aliases)": "([^"]*)"', f.read(700)))
            if "title" in about:
                CATALOG[p.stem] = Entry(p.stem, about.get("group", "world"), about["title"], about.get("aliases", ""))


_described_by_file()

USE = {
    "scaleforms": "RequestScaleformMovie(movie), wait until HasScaleformMovieLoaded(handle), BeginScaleformMovieMethod(handle, method), "
    "one ScaleformMovieMethodAddParam... per value, EndScaleformMovieMethod(), DrawScaleformMovieFullscreen(handle, 255, 255, 255, 255, 0) in every frame",
    "vehicles": "server: CreateVehicleServerSetter(`name`, type, x, y, z, heading), with a type of `fivemforge data vehicle-types`",
    "vehicle-types": "CreateVehicleServerSetter(`adder`, type, x, y, z, heading) on the server",
    "vehicle-colours": "SetVehicleColours(vehicle, primary, secondary); SetVehicleExtraColours(vehicle, pearlescent, wheels)",
    "xenon-colours": "ToggleVehicleMod(vehicle, 22, true); SetVehicleXenonLightsColor(vehicle, value)",
    "vehicle-mods": "SetVehicleModKit(vehicle, 0) once, then SetVehicleMod(vehicle, value, index, false); index -1 is stock",
    "vehicle-slots": "SetVehicleModKit(vehicle, 0) once, then SetVehicleMod(vehicle, id, n, false); n counts from 0, -1 takes the part off",
    "vehicle-bones": "GetEntityBoneIndexByName(vehicle, name); -1 when the model has no such bone",
    "wheel-types": "SetVehicleWheelType(vehicle, value), then SetVehicleMod(vehicle, 23, index, false)",
    "window-tints": "SetVehicleWindowTint(vehicle, value)",
    "plates": "SetVehicleNumberPlateTextIndex(vehicle, value)",
    "lock-states": "SetVehicleDoorsLocked(vehicle, value)",
    "vehicle-doors": "SetVehicleDoorOpen(vehicle, value, false, false)",
    "vehicle-seats": "TaskWarpPedIntoVehicle(ped, vehicle, value)",
    "driving-flags": "TaskVehicleDriveToCoordLongrange(ped, vehicle, x, y, z, speed, flags, stopRange)",
    "vehicle-missions": "TaskVehicleMission(ped, vehicle, target, value, speed, drivingFlags, radius, straightLineDistance, false)",
    "temp-actions": "TaskVehicleTempAction(ped, vehicle, value, milliseconds)",
    "peds": "CreatePed(4, `name`, x, y, z, heading, networked, false) once the model is loaded",
    "ped-components": "SetPedComponentVariation(ped, id, drawable, texture, 0)",
    "ped-props": "SetPedPropIndex(ped, id, drawable, texture, true); ClearPedProp(ped, id)",
    "clothing": "SetPedCollectionComponentVariation(ped, component, collection, drawable_in_collection, texture, 0) keeps its number when clothing "
                "is added; with SetPedComponentVariation(ped, component, drawable, texture, 0) it can move",
    "head-overlays": "SetPedHeadOverlay(ped, id, index, opacity); SetPedHeadOverlayColor(ped, id, colourType, colour, highlight)",
    "face-features": "SetPedFaceFeature(ped, id, scale), scale from -1.0 to 1.0",
    "hair-colours": "SetPedHairTint(ped, colour, highlight)",
    "tattoos": "AddPedDecorationFromHashes(ped, `collection`, `name`)",
    "bones": "AttachEntityToEntity takes GetPedBoneIndex(ped, value), not the value; GetPedBoneCoords(ped, value, 0.0, 0.0, 0.0) takes the value",
    "anims": "RequestAnimDict(dict), wait until HasAnimDictLoaded(dict), TaskPlayAnim(ped, dict, clip, 8.0, -8.0, -1, flags, 0.0, false, false, "
    "false), RemoveAnimDict(dict)",
    "anim-flags": "the flag argument of TaskPlayAnim; 1 loops, 49 loops on the upper body while the player walks",
    "scenarios": "TaskStartScenarioInPlace(ped, name, 0, true); ClearPedTasks(ped) ends it",
    "walk-styles": "RequestClipSet(name), wait until HasClipSetLoaded(name), SetPedMovementClipset(ped, name, 1.0)",
    "ped-config-flags": "SetPedConfigFlag(ped, value, true)",
    "combat-attributes": "SetPedCombatAttributes(ped, value, true)",
    "speeches": "PlayPedAmbientSpeechWithVoiceNative(ped, line, voice, 'SPEECH_PARAMS_FORCE', false)",
    "damage-packs": "ApplyPedDamagePack(ped, name, 0.0, 1.0); ClearPedBloodDamage(ped)",
    "weapons": "GiveWeaponToPed(ped, `name`, ammo, false, true)",
    "weapon-components": "GiveWeaponComponentToPed(ped, `weapon`, `name`)",
    "weapon-tints": "SetPedWeaponTintIndex(ped, `weapon`, id)",
    "ammo": "SetPedAmmoByType(ped, `name`, amount)",
    "explosions": "AddExplosion(x, y, z, value, damageScale, true, false, cameraShake)",
    "firing-patterns": "SetPedFiringPattern(ped, value)",
    "interiors": "RequestIpl(ipl), GetInteriorAtCoords(x, y, z), ActivateInteriorEntitySet(interior, set), RefreshInterior(interior); "
    "with bob74_ipl running, exports.bob74_ipl:<bob74_export>() has the ready-made options",
    "entity-sets": "ActivateInteriorEntitySet(interior, name), then RefreshInterior(interior)",
    "ipls": "RequestIpl(name); RemoveIpl(name)",
    "zones": "GetNameOfZone(x, y, z) returns the code",
    "weather-types": "every client: SetWeatherTypeNowPersist(name), with a name the server sends to all",
    "ped-moods": "SetFacialIdleAnimOverride(ped, name, 0); ClearFacialIdleAnimOverride(ped)",
    "relationship-groups": "SetPedRelationshipGroupHash(ped, `name`); SetRelationshipBetweenGroups(5, `COP`, `name`) once for each direction",
    "audio-flags": "SetAudioFlag(name, true)",
    "props": "CreateObject(`name`, x, y, z, networked, false, false) once the model is loaded; "
    "IsModelInCdimage(`name`) says whether this build has it",
    "door-states": "DoorSystemSetDoorState(door, id, false, false)",
    "sounds": "PlaySoundFrontend(-1, name, set, true); PlaySoundFromEntity(-1, name, entity, set, false, 0)",
    "particles": "RequestNamedPtfxAsset(dict), wait until HasNamedPtfxAssetLoaded(dict), then before every start UseParticleFxAsset(dict) and "
    "StartParticleFxNonLoopedAtCoord(effect, x, y, z, 0.0, 0.0, 0.0, 1.0, false, false, false)",
    "screen-effects": "AnimpostfxPlay(name, 0, false); AnimpostfxStop(name)",
    "timecycles": "SetTimecycleModifier(name); SetTimecycleModifierStrength(1.0); ClearTimecycleModifier()",
    "timecycle-vars": "SetTimecycleModifierVar(modifierName, name, value1, value2) or <name>val1 val2</name> inside TIMECYCLEMOD_FILE XML",
    "visualsettings": "SetVisualSettingFloat(name, value) once on startup; never inside a loop",
    "camera-shakes": "ShakeGameplayCam(name, 1.0); StopGameplayCamShaking(true)",
    "radio-stations": "SetVehRadioStation(vehicle, name)",
    "audio-scenes": "StartAudioScene(name); StopAudioScene(name)",
    "audio-banks": "RequestScriptAudioBank(name, false)",
    "music-events": "PrepareMusicEvent(name); TriggerMusicEvent(name)",
    "alarms": "PrepareAlarm(name); StartAlarm(name, true); StopAlarm(name, true)",
    "cutscenes": "RequestCutscene(name, 8), wait until HasCutsceneLoaded(), StartCutscene(0)",
    "blips": "SetBlipSprite(blip, id)",
    "blip-colours": "SetBlipColour(blip, id)",
    "blip-display": "SetBlipDisplay(blip, id)",
    "markers": "every frame while near: DrawMarker(id, x, y, z, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 1.0, 1.0, 1.0, r, g, b, a, false, false, 2, false, "
    "nil, nil, false)",
    "checkpoints": "CreateCheckpoint(id, x, y, z, nextX, nextY, nextZ, diameter, r, g, b, a, 0); DeleteCheckpoint(checkpoint)",
    "controls": "IsControlJustPressed(0, id); a key the player can change is RegisterKeyMapping(command, description, 'keyboard', 'E')",
    "key-mapper": "RegisterKeyMapping(command, description, mapper, parameter)",
    "fonts": "SetTextFont(value)",
    "gamer-tags": "SetMpGamerTagVisibility(tag, id, true)",
    "task-types": "GetIsTaskActive(ped, id)",
    "script-tasks": "GetScriptTaskStatus(ped, hash); 7 is not running",
    "shape-test-flags": "StartShapeTestLosProbe(x1, y1, z1, x2, y2, z2, flags, entityToIgnore, 4), then GetShapeTestResult(handle) until it is not 1",
    "orphan-modes": "SetEntityOrphanMode(entity, value) on the server",
    "pools": 'server.cfg: increase_pool_size "TxdStore" 6000',
    "net-game-events": 'server.cfg: block_net_game_event "FIRE_EVENT"',
}

# Tables that follow from the native docs without being an enum block there.
_LISTED = {
    "audio-flags": ("SetAudioFlag", "Flags used", "List of", r"^\| (\w+) \|\s*([^|]*?)\s*\|\s*$", ["name", "note"]),
    "vehicle-classes": ("GetVehicleClass", "", "", r"^(\d+): ([A-Z][\w -]+?)\s*$", ["id", "name"]),
    "paint-types": ("SetVehicleModColor_1", "", "", r"^(\d+): (\w+)\s*$", ["id", "name"]),
    "vehicle-types": ("GetVehicleType", "", "", r"^\*\s+((\w+))\s*$", ["name"]),
    "checkpoints": ("CreateCheckpoint", "Checkpoint types", "If using type", r"^(\d+(?:-\d+)?)-{3,}\s*(.+?)\s*$", ["id", "look"]),
    "checkpoint-numbers": ("CreateCheckpoint", "If using type", "", r"^(\d+(?:-\d+)?)-{3,}\s*(.+?)\s*$", ["id", "look"]),
}
_NOTES = {
    "checkpoints": "a range lists its looks in order. These ids are for game builds before 2189; for newer builds the FiveM docs say add about 3, "
                   "and show every one as a picture: https://docs.fivem.net/docs/game-references/checkpoints/",
    "clothing": "pieces of the freemode peds up to game build 2802 (collection mpchristmas3); newer ones are in the game but not here. Numbers "
    "count from 0 and shift when addon clothing is installed: store collection and drawable_in_collection",
    "tattoos": "the game has no English names here: search by zone (torso, left arm, head, right leg), gender, collection or the internal name",
    "vehicle-types": "a script on the server cannot look the type up from a model: store it next to the model (`fivemforge data vehicles <name>` "
    "has it)",
}


# ---- finding and loading a table ------------------------------------------------------------------------

def _flat(text) -> str:
    return re.sub(r"[^a-z0-9]", "", str(text).lower().replace("color", "colour"))


@functools.lru_cache(maxsize=1)
def _aliases() -> dict[str, str]:
    out = {}
    for e in CATALOG.values():
        for a in [e.name, e.enum, *e.aliases.split()]:
            if a:
                out[_flat(a)] = e.name
    for name in enums():
        out.setdefault(_flat(name), name)
    return out


def known(name: str) -> str | None:
    """The table a word means: its name, an alias, singular or plural, or the enum name of the native docs."""
    flat = _flat(name)
    return next(
        (
            _aliases()[k]
            for k in (flat, flat + "s", flat.removesuffix("s"), flat.removesuffix("ids").removesuffix("id") + "s", flat + "es", "e" + flat)
            if k in _aliases()
        ),
        None,
    )


def resolve(name: str) -> str:
    """The table a word means, or a ForgeError with the nearest ones."""
    hit = known(name)
    if hit:
        return hit
    flat, names = _flat(name), _aliases()
    near = list(dict.fromkeys(names[k] for k in difflib.get_close_matches(flat, names, 4, 0.7)))
    word = re.compile(rf"\b{re.escape(_norm(name))}")
    near += [e.name for e in CATALOG.values() if flat and word.search(_norm(f"{e.name} {e.title}")) and e.name not in near]
    raise ForgeError(f"no table {name!r}", f"did you mean: {', '.join(near[:6])}" if near else "`fivemforge data` lists the tables",
                     next=f"fivemforge data {near[0]}" if near else f'fivemforge search "{name}"')


@functools.lru_cache(maxsize=1)
def enums() -> dict[str, dict]:
    """Enum blocks of the native docs: {eName: {native, rows}}."""
    return natives.from_natives("native-enums", _enums)


def _enums() -> dict[str, dict]:
    out: dict[str, dict] = {}
    for r in natives.load():
        text = r.get("d", "") + "\n" + r.get("rd", "")
        for m in re.finditer(r"enum(?: class)?\s+(\w+)\s*(?::\s*\w+\s*)?\{(.*?)\}", text, re.S):
            rows = [[v, n, c] for n, v, c in data_sources.c_enum(m[2])]
            if len(rows) > len(out.get(m[1], {}).get("rows", [])):
                out[m[1]] = {"native": r["l"], "rows": rows}
    return out


@functools.lru_cache(maxsize=None)
def table(name: str, download: bool = True) -> Table | None:
    """The table by its catalogue name, with what the forge adds to it. A missing one is downloaded, or None when download is off."""
    t = _load(name, download)
    if t:
        for key, more in _additions().items():
            if key.partition("#")[0] == name:
                _add(t, more)
    return t


@functools.lru_cache(maxsize=1)
def _additions() -> dict:
    return load_json(data_sources.SHIPPED / "additions.json")["tables"]


def _add(t: Table, more: dict) -> None:
    """A column such as `use` and missing rows, for a table that comes from another source. `more` maps a cell of the row to the new text."""
    if more.get("upper"):
        t.rows = sorted({r[0].upper(): [r[0].upper(), *r[1:]] for r in t.rows}.values())
    have = {str(r[0]) for r in t.rows}
    t.rows = [list(r) for r in t.rows] + [r + [None] * (len(t.columns) - len(r)) for r in more.get("rows", []) if str(r[0]) not in have]
    if more.get("upper"):
        t.rows.sort()
    said = more["more"]
    t.columns = [*t.columns, more["column"]]
    for r in t.rows:
        r.append(next((said[str(c)] for c in r[:2] if str(c) in said), None if more["column"] == "base" else ""))
    if more.get("source"):
        t.source += "; " + more["source"]


def _load(name: str, download: bool) -> Table | None:
    e = CATALOG.get(name)
    if (e and e.enum) or name in enums():
        x = enums().get(e.enum if e else name)
        if x:
            noted = any(r[2] for r in x["rows"])
            return Table(name, e.title if e else f"enum used by {x['native']}", ["value", "name", *(["note"] if noted else [])],
                         [r if noted else r[:2] for r in x["rows"]], f"native documentation, {x['native']}", entry=e)
    if name in _LISTED:
        native, start, end, pattern, columns = _LISTED[name]
        text = natives.index()["by_lua"][native][0]["d"].replace("\r", "")
        text = text[text.find(start) if start else 0:text.find(end) if end else None]
        rows = [[int(a) if a.isdigit() else a, b][: len(columns)] for a, b in re.findall(pattern, text, re.M)]
        return Table(name, e.title, columns, rows, f"native documentation, {native}", note=_NOTES.get(name, ""), entry=e)
    raw, fresh = _raw(name), False
    if raw is None:
        job = data_sources.build_for(name)
        if not download or not job:
            return None
        try:
            raw, fresh = data_sources.fetch([job])[name], True
        except ForgeError as x:
            raise ForgeError(
                f"the table {name} is not on this PC and could not be downloaded: {x}",
                "with a connection, fetch all small tables at once",
                next="fivemforge setup gamedata",
            ) from x
    source = raw["source"] + (f" of {raw['date']}" if raw.get("date") else "")
    return Table(
        name,
        e.title if e else name,
        raw["columns"],
        raw["rows"],
        source,
        str(raw.get("build") or ""),
        raw.get("note") or _NOTES.get(name, ""),
        e,
        fresh,
    )


def _raw(name: str) -> dict | None:
    """A shipped or downloaded file. The downloaded one knows more or is newer, unless the shipped one is a later state of the same source."""
    ship, down = data_sources.SHIPPED / f"{name}.json", data_sources.tables_dir() / f"{name}.json.gz"
    a = load_json(ship) if ship.is_file() else None
    try:
        b = json.loads(gzip.decompress(down.read_bytes())) if down.is_file() else None
    except (OSError, ValueError, EOFError):
        b = None
    if a and b:
        if a["source"] == b["source"] and a.get("date", "") > b.get("date", ""):
            return a
        if "note" in a and not b.get("note"):
            b["note"] = a["note"]
        if b["source"] == data_sources.SOURCES["dumps"].title:    # the docs know a few rows the dump lacks
            have = {r[0] for r in b["rows"]}
            at = [a["columns"].index(c) if c in a["columns"] else None for c in b["columns"]]
            b["rows"] += [[None if i is None else r[i] for i in at] for r in a["rows"] if r[0] not in have]
    return b or a


def available() -> list[str]:
    """Catalogue tables that answer without a download."""
    have = {p.name.split(".")[0] for folder in (data_sources.SHIPPED, data_sources.tables_dir()) if folder.is_dir() for p in folder.glob("*.json*")}
    return [n for n, e in CATALOG.items() if e.enum or n in _LISTED or n in have]


# ---- searching a table ----------------------------------------------------------------------------------


def _cell(x) -> str:
    return " ".join(map(str, x)) if isinstance(x, list) else "" if x is None else str(x)


def _norm(text: str) -> str:
    return re.sub(r"[\s_@/.-]+", " ", text.lower().replace("color", "colour")).strip()


def key_columns(t: Table) -> list[int]:
    """Columns that identify a row: ids, names, labels, codes."""
    return [
        i
        for i, c in enumerate(t.columns)
        if c
        in (
            "id",
            "value",
            "bit",
            "name",
            "label",
            "place",
            "code",
            "dict",
            "parameter",
            "key",
            "type",
            "hash",
            "build",
            "aliases",
            "enum",
            "file_prefix",
            "voice",
            "use",
            "hex",
            "look",
        )
    ]


def search(t: Table, text: str) -> tuple[list, list, bool]:
    """(rows that are exactly this, rows that contain every word best first, whether words had to be dropped)."""
    want = _norm(text)
    if not want:
        return [], t.rows, False
    keys, flat = key_columns(t), _flat(text)
    number = _number(text)
    exact, found = [], []
    called = CALLED.get(t.name, {})
    for k, v in called.items():
        want = re.sub(rf"\b{k}s?\b", v, want) if " " in k else want
    asked = want.split()
    for n, row in enumerate(t.rows):
        cells = [_cell(row[i]) for i in keys]
        if (
            any(_flat(c) == flat for c in cells)
            or any(_flat(c).endswith(flat) and _norm(c).endswith(" " + want) and _prefixed(t, c, want) for c in cells)
            or number is not None
            and any(isinstance(row[i], int) and not isinstance(row[i], bool) and row[i] in (number, number & 0xFFFFFFFF) for i in keys)
        ):
            exact.append(row)
            continue
        name, rest = _norm(" ".join(cells)), _norm(" ".join(_cell(c) for c in row))
        score, hits = 0.0, 0
        for w in asked:
            best = 0.0
            for v in {w, SAME.get(w, w), called.get(w, w), w[:-1] if len(w) > 3 and w.endswith("s") else w}:
                part = (
                    0.0
                    if v not in rest or len(v) < 3 and not re.search(rf"\b{re.escape(v)}\b", rest)
                    else 1.0
                    if v not in name
                    else 2.0
                    if not re.search(rf"\b{re.escape(v)}", name)
                    else 4.0
                    if re.search(rf"\b{re.escape(v)}\b", name)
                    else 3.0
                )
                best = max(best, part - (0.2 if v != w else 0))
            score += best
            hits += best > 0
        if hits:
            found.append((hits, score - len(name) / 400, -n, row))
    top = max((f[0] for f in found), default=0)
    full = [f for f in found if f[0] == len(asked)]
    partial = not full and not exact and top > 0
    pick = full or ([] if exact else [f for f in found if f[0] == top])
    pick.sort(key=lambda f: (-f[1], -f[2]))
    return exact, [f[3] for f in pick], partial


def _prefixed(t: Table, cell: str, want: str) -> bool:
    return _norm(cell).removesuffix(" " + want) in PREFIX


def _number(text: str) -> int | None:
    m = re.fullmatch(r"-?\d+|-?0x[0-9a-fA-F]+", text.strip())
    return int(text, 0 if "x" in text.lower() else 10) if m else None


def _alike(t: Table, text: str) -> list[str]:
    words = set(_norm(text).split())
    want = [n for k, v in LIKE.get(t.name, {}).items() if words & set(k.split()) for n in v.split()]
    names = {_flat(r[t.columns.index("name")].removeprefix("radar_")): r for r in t.rows} if want else {}
    return [f"{names[_flat(n)][0]} {names[_flat(n)][1]}" for n in dict.fromkeys(want)]


def suggest(t: Table, text: str) -> list[str]:
    if alike := _alike(t, text):
        return alike[:6]
    names = {
        _flat(_cell(row[i])): _cell(row[i])
        for row in t.rows
        for i in key_columns(t)
        if t.columns[i] in ("name", "label", "place", "dict", "code", "type", "key")
    }
    return [names[k] for k in difflib.get_close_matches(_flat(text), names, 5, 0.65)]


def near(t: Table, pos: tuple, rows: list) -> list:
    """Rows sorted by distance from a position, with the distance appended (rows without coordinates are left out)."""
    if not {"x", "y"} <= set(t.columns):
        raise ForgeError(f"{t.name} has no coordinates", "tables with coordinates: interiors, mlos, ipls, places, garages, zones")
    at = [t.columns.index(c) for c in "xyz" if c in t.columns]
    out = [(math.dist([r[i] for i in at], pos[: len(at)]), r) for r in rows if all(r[i] is not None for i in at)]
    return [[*r, round(d, 1)] for d, r in sorted(out, key=lambda x: x[0])]


# ---- flags ----------------------------------------------------------------------------------------------

def is_flags(t: Table) -> bool:
    """True for a bit field (not for a list of ids that happens to be called flags)."""
    if "bit" in t.columns:
        return True
    if "value" not in t.columns or not (t.entry and t.entry.enum or t.name).lower().endswith("flags"):
        return False
    values = [r[0] for r in t.rows if isinstance(r[0], int) and r[0] > 0]
    return len(values) > 2 and sum(v & (v - 1) == 0 for v in values) > 0.7 * len(values)


def bits(t: Table) -> list[tuple[str, int, str]]:
    """(set, value, name) of every flag; set is the handling field, else ''."""
    c = {n: i for i, n in enumerate(t.columns)}
    if "bit" in c:
        return [(r[c["field"]] if "field" in c else "", 1 << r[c["bit"]], r[c["name"]]) for r in t.rows]
    return [("", r[0], r[1]) for r in t.rows if isinstance(r[0], int) and r[0] > 0 and r[0] & (r[0] - 1) == 0]


def decode(t: Table, value: int, only: str = "") -> dict:
    """The flags a number holds, per set."""
    if not 0 <= value < 1 << 33:
        raise ForgeError(f"{value} is not a 32-bit flag value", "give a positive number, or 0x... for hexadecimal")
    sets: dict[str, dict] = {}
    for name, bit, flag in bits(t):
        if only and name != only:
            continue
        s = sets.setdefault(name, {"flags": [], "unknown": value})
        if value & bit:
            s["flags"].append(flag)
            s["unknown"] &= ~bit
    for s in sets.values():
        s["unknown_bits"] = [i for i in range(33) if s["unknown"] >> i & 1]
        if not s.pop("unknown"):
            del s["unknown_bits"]
    return {"value": value, "hex": f"{value:X}", **(sets[""] if "" in sets else {"sets": sets})}


def encode(t: Table, names: list[str]) -> dict | None:
    """The number for a list of flag names; None when the words are no flag names at all."""
    known = {}
    for s, bit, flag in bits(t):
        known.setdefault(_flat(flag), (s, bit, flag))
        known.setdefault(_flat(re.sub(r"^(FLAG|MF|HF|DF|CF|AF|PCF|FLAG)_", "", flag)), (s, bit, flag))
    picked = [known.get(_flat(n)) for n in names]
    if not any(picked):
        return None
    for n, p in zip(names, picked):
        if p is None:
            near = [known[k][2] for k in difflib.get_close_matches(_flat(n), known, 3, 0.6)]
            raise ForgeError(
                f"{n} is no flag of {t.name}",
                f"did you mean: {', '.join(dict.fromkeys(near))}" if near else "names as the table has them",
                next=f"fivemforge data {t.name}",
            )
    if len({p[0] for p in picked}) > 1:
        raise ForgeError("these flags belong to different fields: " + ", ".join(f"{p[2]} is in {p[0]}" for p in picked), "sum them up per field")
    value = functools.reduce(lambda a, p: a | p[1], picked, 0)
    return {**({"field": picked[0][0]} if picked[0][0] else {}), "flags": [p[2] for p in picked], "value": value, "hex": f"{value:X}"}


# ---- hashes ---------------------------------------------------------------------------------------------

def hash_forms(h: int) -> dict:
    return {"signed": signed32(h), "unsigned": h, "hex": f"0x{h:08X}"}


# Columns whose text the game hashes.
HASHED = {"name", "model", "dict", "handling", "layout", "set", "effect", "collection", "bone", "ymap"}


def names() -> list[tuple[str, str]]:
    """(name, table) of everything local whose joaat may turn up as a number."""
    out: dict[tuple[str, str], None] = {}
    for n in available():
        t = table(n, download=False)
        if t is None or n in ("text-format", "zones", "strings", "languages"):
            continue
        for i in [i for i, c in enumerate(t.columns) if c in HASHED]:
            for row in t.rows:
                if isinstance(row[i], str) and row[i]:
                    out.setdefault((row[i], n))
    extra = data_sources.tables_dir() / "strings.json.gz"
    if extra.is_file():
        out.update({(r[0], "game strings"): None for r in json.loads(gzip.decompress(extra.read_bytes()))["rows"]})
    return list(out)


def forget() -> None:
    """Drop what is cached in memory after a download."""
    table.cache_clear()
    enums.cache_clear()
    _aliases.cache_clear()
