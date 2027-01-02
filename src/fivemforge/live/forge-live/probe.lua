-- Loads one asset after another in the game, measures it and says step by step what happened. `fivemforge probe` fills the list.
-- Each step is a line in the F8 console and in the log of the client: PROBE|car|mycar|model loaded|ok|812 ms
ForgeProbe = {}

local SPOT <const> = vector3(-1336.0, -3044.0, 13.95) -- open tarmac at the airport
local LOAD_MS <const> = 15000

local steps = {}
local kind, name
local model ---@type integer the model of this name, or the hash of the list when the name is not known
local made, fx, camera, sound ---@type integer?, integer?, integer?, integer?
local dancing = false
local home ---@type vector4?

---@param step string
---@param ok any
---@param value any?
---@return boolean
local function note(step, ok, value)
    ok = ok and true or false
    value = value ~= nil and tostring(value) or nil
    steps[#steps + 1] = { kind = kind, name = name, step = step, ok = ok, value = value }
    print(('PROBE|%s|%s|%s|%s|%s'):format(kind, name, step, ok and 'ok' or 'FAIL', value or ''))
    return ok
end

---@param step string
---@param ready fun(): any
---@return boolean
local function arrives(step, ready)
    local from = GetGameTimer()
    while not ready() do
        if GetGameTimer() - from > LOAD_MS then return note(step, false, ('not within %d s'):format(LOAD_MS // 1000)) end
        Wait(0)
    end
    return note(step, true, ('%d ms'):format(GetGameTimer() - from))
end

---@return integer?
local function load()
    if not note('model known', IsModelInCdimage(model)) then return nil end
    RequestModel(model)
    return arrives('model loaded', function() return HasModelLoaded(model) end) and model or nil
end

---@param from vector3
---@param to vector3
---@param skip integer
---@return boolean hit, integer entity
local function ray(from, to, skip)
    local handle = StartExpensiveSynchronousShapeTestLosProbe(from.x, from.y, from.z, to.x, to.y, to.z, 511, skip, 4)
    local _, hit, _, _, entity = GetShapeTestResult(handle)
    return hit == 1, entity
end

---@param at vector3
local function go(at)
    local ped = PlayerPedId()
    SetEntityCoordsNoOffset(ped, at.x, at.y, at.z, false, false, false)
    FreezeEntityPosition(ped, true)
    local from = GetGameTimer()
    while not HasCollisionLoadedAroundEntity(ped) and GetGameTimer() - from < LOAD_MS do
        RequestCollisionAtCoord(at.x, at.y, at.z)
        Wait(50)
    end
end

-- To the tarmac, unless the player is there.
local function arrive()
    local ped = PlayerPedId()
    if not home then
        local c = GetEntityCoords(ped)
        home = vector4(c.x, c.y, c.z, GetEntityHeading(ped))
        NetworkOverrideClockTime(12, 0, 0)
        SetWeatherTypeNowPersist('EXTRASUNNY')
    end
    if #(GetEntityCoords(ped) - SPOT) > 60.0 then go(SPOT + vector3(6.0, 0.0, 1.0)) end
    FreezeEntityPosition(ped, false)
end

-- Takes away what the last asset left behind.
function ForgeProbe.clean()
    if made then DeleteEntity(made) end
    if fx then StopParticleFxLooped(fx, false) end
    if sound then
        StopSound(sound)
        ReleaseSoundId(sound)
    end
    if camera then
        RenderScriptCams(false, false, 0, true, true)
        DestroyCam(camera, false)
    end
    if dancing then ClearPedTasksImmediately(PlayerPedId()) end
    made, fx, sound, camera, dancing = nil, nil, nil, nil, false
end

-- The player goes back to where the first asset was asked for.
function ForgeProbe.leave()
    ForgeProbe.clean()
    if not home then return end
    go(home.xyz)
    local ground, z = GetGroundZFor_3dCoord(home.x, home.y, home.z + 1.0, false)
    if not ground then
        go(SPOT + vector3(6.0, 0.0, 1.0)) -- nothing to stand on there: early in localGame, or the map never came
    elseif home.z - z > 3.0 then
        go(vector3(home.x, home.y, z + 1.0))
    end
    SetEntityHeading(PlayerPedId(), home.w)
    FreezeEntityPosition(PlayerPedId(), false)
    NetworkClearClockTimeOverride()
    ClearWeatherTypePersist()
    home = nil
end

-- ---- what is measured ----------------------------------------------------------------------------------------------------

local probes = {}

---@param want { mass: number?, seats: integer?, mods: table<string, integer>? }
function probes.car(want)
    local hash = load()
    if not hash or not note('is a vehicle', IsModelAVehicle(hash)) then return end
    made = CreateVehicle(hash, SPOT.x, SPOT.y, SPOT.z + 1.0, 0.0, false, false)
    local car = made
    if not note('spawns', DoesEntityExist(car)) then return end
    local mass = GetVehicleHandlingFloat(car, 'CHandlingData', 'fMass')
    note('handling', not want.mass or math.abs(mass - want.mass) < 0.5, ('mass %.0f'):format(mass))
    local seats = GetVehicleModelNumberOfSeats(hash)
    note('seats', seats > 0 and (not want.seats or seats == want.seats), seats)
    local label = GetLabelText(GetDisplayNameFromVehicleModel(hash))
    note('has a name', label ~= 'NULL' and label ~= '', label)
    SetVehicleModKit(car, 0)
    for id, count in pairs(want.mods or {}) do
        local found = GetNumVehicleMods(car, math.floor(tonumber(id) or 0))
        note(('tuning parts of type %s'):format(id), found == count, found)
    end
    Wait(2000)
    local at = GetEntityCoords(car)
    note('stands on its wheels', at.z - SPOT.z > -1.0 and at.z - SPOT.z < 3.0, ('%.2f m above the ground'):format(at.z - SPOT.z))
    if IsThisModelACar(hash) then
        SetVehicleForwardSpeed(car, 8.0)
        Wait(1000)
        local away = #(GetEntityCoords(car) - at)
        note('rolls', away > 3.0 and away < 15.0, ('%.1f m in a second'):format(away))
    end
    SetModelAsNoLongerNeeded(hash)
end

---@param want { collision: boolean?, moves: boolean? }
function probes.prop(want)
    local hash = load()
    if not hash then return end
    local low, high = GetModelDimensions(hash)
    local size = high - low
    note('has a size', #size > 0.01, ('%.2f x %.2f x %.2f m'):format(size.x, size.y, size.z))
    made = CreateObjectNoOffset(hash, SPOT.x, SPOT.y, SPOT.z + 30.0, false, false, false)
    local prop = made
    if not note('spawns', DoesEntityExist(prop)) then return end
    if want.collision then
        FreezeEntityPosition(prop, true)
        Wait(250)
        local middle, reach = GetEntityCoords(prop) + (low + high) / 2, vector3(0.0, 0.0, size.z + 1.0)
        local hit, entity = ray(middle + reach, middle - reach, 0)
        note('is solid', hit and entity == prop, hit and entity == prop and 'hit from above' or 'nothing hit')
    end
    if want.moves then
        SetEntityCoordsNoOffset(prop, SPOT.x + 4.0, SPOT.y, SPOT.z + 0.3 - low.z, false, false, false)
        FreezeEntityPosition(prop, false)
        ActivatePhysics(prop)
        Wait(1500)
        local at = GetEntityCoords(prop)
        local height = at.z + low.z - SPOT.z
        note('comes to rest on the ground', height > -1.0 and height < 0.2, ('%.2f m above it'):format(height))
        SetEntityVelocity(prop, 5.0, 0.0, 1.0)
        Wait(1000)
        local away = #(GetEntityCoords(prop) - at)
        note('moves when it is pushed', away > 0.3 and away < 20.0, ('%.1f m'):format(away))
    end
    SetModelAsNoLongerNeeded(hash)
end

---@param want { coords: number[] }
function probes.placed(want)
    if not note('model known', IsModelInCdimage(model)) then return end
    go(vector3(want.coords[1], want.coords[2], want.coords[3] + 2.0))
    arrives('the map loads it', function() return HasModelLoaded(model) end)
end

-- Walks from the street through the door. `through` holds a point before it and one behind it.
---@param from vector3
---@param to vector3
local function walk_in(from, to)
    local ped = PlayerPedId()
    go(from)
    FreezeEntityPosition(ped, false)
    Wait(1000)
    note('outside is no room', GetInteriorFromEntity(ped) == 0)
    TaskGoStraightToCoord(ped, to.x, to.y, to.z, 1.0, 10000, 0.0, 0.3)
    local started, jump, last = GetGameTimer(), 0.0, GetEntityCoords(ped)
    while GetGameTimer() - started < 10000 and #(GetEntityCoords(ped).xy - to.xy) > 0.8 do
        Wait(0)
        local now = GetEntityCoords(ped)
        jump, last = math.max(jump, #(now - last)), now
    end
    Wait(500)
    note('walked through the door', #(GetEntityCoords(ped).xy - to.xy) < 1.5, ('%.1f s, longest step %.2f m'):format((GetGameTimer() - started) / 1000, jump))
    note('is inside', GetInteriorFromEntity(ped) ~= 0)
    ClearPedTasksImmediately(ped)
end

---@param want { coords: number[], rooms: integer?, portals: integer?, room: string?, through: number[][]? }
function probes.interior(want)
    local at, ped = vector3(want.coords[1], want.coords[2], want.coords[3]), PlayerPedId()
    go(at)
    local id = 0
    if not arrives('interior exists', function() id = GetInteriorAtCoords(at.x, at.y, at.z) return id ~= 0 end) then return end
    PinInteriorInMemory(id)
    arrives('interior ready', function() return IsInteriorReady(id) end)
    local rooms, portals = GetInteriorRoomCount(id), GetInteriorPortalCount(id)
    note('rooms', not want.rooms or rooms == want.rooms, rooms)
    note('portals', not want.portals or portals == want.portals, portals)
    note('floor', (ray(at, at - vector3(0.0, 0.0, 5.0), ped)))
    FreezeEntityPosition(ped, false)
    Wait(1500)
    local key = GetRoomKeyFromEntity(ped) & 0xffffffff
    local right = want.room and key == joaat(want.room) & 0xffffffff
    note('player is in the room', key ~= 0 and (not want.room or right), right and want.room or ('%08x'):format(key))
    note('did not fall', #(GetEntityCoords(ped) - at) < 4.0)
    if want.through then walk_in(vector3(table.unpack(want.through[1])), vector3(table.unpack(want.through[2]))) end
    UnpinInterior(id)
end

---@param who string
---@return integer?
local function person(who)
    local hash = joaat(who)
    RequestModel(hash)
    if not arrives('ped loaded', function() return HasModelLoaded(hash) end) then return nil end
    made = CreatePed(4, hash, SPOT.x, SPOT.y, SPOT.z, 0.0, false, false)
    SetPedDefaultComponentVariation(made)
    SetModelAsNoLongerNeeded(hash)
    return made
end

---@param ped integer
---@param want { component: integer?, prop: integer? }
---@param index integer
local function wear(ped, want, index)
    if want.component then
        SetPedCollectionComponentVariation(ped, want.component, name, index, 0, 0)
    else
        SetPedCollectionPropIndex(ped, want.prop, name, index, 0, true)
    end
end

---@param want { model: string, component: integer?, prop: integer?, count: integer }
function probes.clothing(want)
    local ped = person(want.model)
    if not ped then return end
    local count
    if want.component then
        count = GetNumberOfPedCollectionDrawableVariations(ped, want.component, name)
    else
        count = GetNumberOfPedCollectionPropDrawableVariations(ped, want.prop, name)
    end
    local slot = want.component and ('component %d'):format(want.component) or ('prop %d'):format(want.prop)
    note('pieces of ' .. slot, count == want.count, count)
    local late = 0
    for i = 0, count - 1 do
        wear(ped, want, i)
        if not arrives(('piece %d of %s'):format(i, slot), function() return HaveAllStreamingRequestsCompleted(ped) end) then late = late + 1 end
        if late == 3 then return note('the other pieces', false, 'not tried after three failures') end
    end
end

---@param want { damage: number?, components: string[]? }
function probes.weapon(want)
    local hash, ped = joaat(name), PlayerPedId()
    if not note('weapon known', IsWeaponValid(hash)) then return end
    RequestWeaponAsset(hash, 31, 0)
    if not arrives('weapon loaded', function() return HasWeaponAssetLoaded(hash) end) then return end
    GiveWeaponToPed(ped, hash, 30, false, true)
    note('ped has it', HasPedGotWeapon(ped, hash, false))
    arrives('visible in the hand', function() return GetCurrentPedWeaponEntityIndex(ped, 0) ~= 0 end)
    local damage = GetWeaponDamage(hash, 0)
    note('damage', not want.damage or math.abs(damage - want.damage) < 0.1, ('%.1f'):format(damage))
    for _, part in ipairs(want.components or {}) do note('takes ' .. part, DoesWeaponTakeWeaponComponent(hash, joaat(part))) end
    RemoveWeaponFromPed(ped, hash)
end

---@param want { bank: string?, set: string }
function probes.sound(want)
    if want.bank and not arrives('bank loaded', function() return RequestScriptAudioBank(want.bank, false) end) then return end
    sound = GetSoundId()
    PlaySoundFrontend(sound, name, want.set, true)
    Wait(50)
    note('plays', not HasSoundFinished(sound))
end

-- A car with the engine on, for whoever listens to a station.
local function radio_car()
    local hash <const> = `blista`
    RequestModel(hash)
    if not arrives('a car to listen in', function() return HasModelLoaded(hash) end) then return nil end
    made = CreateVehicle(hash, SPOT.x, SPOT.y, SPOT.z + 0.5, 0.0, false, false)
    SetModelAsNoLongerNeeded(hash)
    SetPedIntoVehicle(PlayerPedId(), made, -1)
    SetVehicleEngineOn(made, true, true, false)
    SetVehicleRadioEnabled(made, true)
    Wait(500)
    SetVehRadioStation(made, name)
    return made
end

function probes.radio()
    if not radio_car() then return end
    arrives('the station plays', function() return GetPlayerRadioStationName() == name end)
    local label = GetLabelText(name)
    note('has a name on the wheel', label ~= 'NULL' and label ~= '', label)
    Wait(3000)
    note('it is still on after 3 seconds', GetPlayerRadioStationName() == name, ('text of the track %d'):format(GetAudibleMusicTrackTextId()))
end

---@param want { clip: string }
function probes.anim(want)
    if not note('dictionary known', DoesAnimDictExist(name)) then return end
    RequestAnimDict(name)
    if not arrives('dictionary loaded', function() return HasAnimDictLoaded(name) end) then return end
    local seconds, ped = GetAnimDuration(name, want.clip), PlayerPedId()
    if not note(('clip %s'):format(want.clip), seconds > 0.0, ('%.2f s'):format(seconds)) then return end
    TaskPlayAnim(ped, name, want.clip, 8.0, 8.0, -1, 1, 0.0, false, false, false)
    Wait(500)
    note(('plays %s'):format(want.clip), IsEntityPlayingAnim(ped, name, want.clip, 3))
    ClearPedTasksImmediately(ped)
    RemoveAnimDict(name)
end

---@param want { effect: string, once: boolean? }
function probes.effect(want)
    RequestNamedPtfxAsset(name)
    if not arrives('asset loaded', function() return HasNamedPtfxAssetLoaded(name) end) then return end
    UseParticleFxAsset(name)
    if want.once then
        note(('%s starts'):format(want.effect), StartParticleFxNonLoopedAtCoord(want.effect, SPOT.x, SPOT.y, SPOT.z + 1.0, 0.0, 0.0, 0.0, 1.0, false, false, false))
    else
        fx = StartParticleFxLoopedAtCoord(want.effect, SPOT.x, SPOT.y, SPOT.z + 1.0, 0.0, 0.0, 0.0, 1.0, false, false, false, false)
        Wait(250)
        note(('%s burns'):format(want.effect), fx ~= 0 and DoesParticleFxLoopedExist(fx))
    end
    RemoveNamedPtfxAsset(name)
end

---@param want { pictures: string[]? }
function probes.texture(want)
    RequestStreamedTextureDict(name, false)
    if not arrives('dictionary loaded', function() return HasStreamedTextureDictLoaded(name) end) then return end
    for _, picture in ipairs(want.pictures or {}) do
        local size = GetTextureResolution(name, picture)
        note(('picture %s'):format(picture), size.x > 4.0, ('%.0f x %.0f'):format(size.x, size.y))
    end
    SetStreamedTextureDictAsNoLongerNeeded(name)
end

---@param want { picture: string }
function probes.tattoo(want)
    RequestStreamedTextureDict(want.picture, false)
    arrives('picture loaded', function() return HasStreamedTextureDictLoaded(want.picture) end)
    SetStreamedTextureDictAsNoLongerNeeded(want.picture)
end

function probes.ped()
    local hash = load()
    if not hash or not note('is a ped', IsModelAPed(hash)) then return end
    made = CreatePed(4, hash, SPOT.x, SPOT.y, SPOT.z, 0.0, false, false)
    if not note('spawns', DoesEntityExist(made)) then return end
    SetPedDefaultComponentVariation(made)
    Wait(1500)
    local height = GetEntityCoords(made).z - SPOT.z
    note('stands', height > -1.0 and height < 3.0, ('%.2f m above the ground'):format(height))
    SetModelAsNoLongerNeeded(hash)
end

---@param entry table
local function take(entry)
    kind, name = tostring(entry.kind), tostring(entry.name)
    model = entry.hash or joaat(name)
end

---@param entry table one row of the list
---@return { kind: string, name: string, step: string, ok: boolean, value: string? }[]
function ForgeProbe.run(entry)
    take(entry)
    steps = {}
    print(('PROBE|%s|%s|begin|ok|'):format(kind, name))
    local ok, err = pcall(function()
        if not probes[entry.kind] then error('no probe for this kind', 0) end
        ForgeProbe.clean()
        arrive()
        probes[entry.kind](entry)
    end)
    if not ok then note('script', false, err) end
    ForgeProbe.clean()
    FreezeEntityPosition(PlayerPedId(), false)
    print(('PROBE|%s|%s|end|ok|'):format(kind, name))
    return steps
end

-- ---- what a person looks at ------------------------------------------------------------------------------------------------

---@param from vector3
---@param to vector3
local function look_at(from, to)
    camera = CreateCamWithParams('DEFAULT_SCRIPTED_CAMERA', from.x, from.y, from.z, 0.0, 0.0, 0.0, 50.0, false, 2)
    PointCamAtCoord(camera, to.x, to.y, to.z)
    RenderScriptCams(true, false, 0, true, true)
end

---@param entity integer
---@param hash integer
local function filmed(entity, hash)
    local low, high = GetModelDimensions(hash)
    local reach = math.max(#(high - low), 0.5)
    look_at(GetOffsetFromEntityInWorldCoords(entity, reach * 0.8, reach * 0.9, reach * 0.4), GetEntityCoords(entity) + (low + high) / 2)
end

-- In a room: from the middle into the direction where most can be seen. Before a map: from the side.
---@param want { kind: string, coords: number[]?, through: number[][]? }
local function film_place(want)
    local at = vector3(want.coords[1], want.coords[2], want.coords[3])
    if want.through then
        local door, inside = vector3(table.unpack(want.through[1])), vector3(table.unpack(want.through[2]))
        return look_at(door + (door - inside) * 1.6 + vector3(0.0, 0.0, 0.8), inside + vector3(0.0, 0.0, 0.3))
    end
    if want.kind == 'placed' then return look_at(at + vector3(4.0, 4.0, 2.5), at + vector3(0.0, 0.0, 0.4)) end
    local best, far = vector3(1.0, 0.0, 0.0), 0.0
    for i = 0, 7 do
        local way = vector3(math.cos(i * math.pi / 4), math.sin(i * math.pi / 4), 0.0)
        for reach = 1, 12 do
            if ray(at, at + way * reach, PlayerPedId()) then break end
            if reach > far then best, far = way, reach end
        end
    end
    look_at(at - best * 0.8 + vector3(0.0, 0.0, 0.7), at + best * 3.0)
end

local shows = {}

function shows.car()
    made = CreateVehicle(model, SPOT.x, SPOT.y, SPOT.z + 0.5, 0.0, false, false)
    SetVehicleOnGroundProperly(made)
end

function shows.prop()
    made = CreateObject(model, SPOT.x, SPOT.y, SPOT.z, false, false, false)
    PlaceObjectOnGroundProperly(made)
end

function shows.placed(want) go(vector3(want.coords[1] + 3.0, want.coords[2], want.coords[3] + 1.0)) end

function shows.interior(want) go(vector3(want.coords[1], want.coords[2], want.coords[3])) end

function shows.clothing(want)
    local ped = person(want.model)
    if not ped then return end
    wear(ped, want, 0)
    TaskWanderStandard(ped, 10.0, 10)
end

function shows.tattoo(want)
    local ped = person(want.model)
    if not ped then return end
    for _, slot in ipairs({ 3, 8, 11 }) do SetPedComponentVariation(ped, slot, 15, 0, 0) end -- bare arms and chest
    AddPedDecorationFromHashes(ped, joaat(want.collection), joaat(name))
end

function shows.ped()
    made = CreatePed(4, model, SPOT.x, SPOT.y, SPOT.z, 0.0, false, false)
    SetPedDefaultComponentVariation(made)
    SetBlockingOfNonTemporaryEvents(made, true) -- it is there to be looked at: no fight when somebody walks into it
    SetEntityInvincible(made, true)
    FreezeEntityPosition(made, true)
end

function shows.weapon() GiveWeaponToPed(PlayerPedId(), joaat(name), 60, false, true) end

function shows.sound(want)
    for _ = 1, 3 do
        PlaySoundFrontend(-1, name, want.set, true)
        Wait(1200)
    end
end

function shows.radio() radio_car() end

function shows.anim(want)
    TaskPlayAnim(PlayerPedId(), name, want.clip, 8.0, 8.0, -1, 1, 0.0, false, false, false)
    dancing = true
end

function shows.effect(want)
    UseParticleFxAsset(name)
    if want.once then
        StartParticleFxNonLoopedAtCoord(want.effect, SPOT.x, SPOT.y, SPOT.z + 1.0, 0.0, 0.0, 0.0, 1.0, false, false, false)
    else
        fx = StartParticleFxLoopedAtCoord(want.effect, SPOT.x, SPOT.y, SPOT.z + 1.0, 0.0, 0.0, 0.0, 1.0, false, false, false, false)
    end
end

-- Other files of the probe add kinds of their own to these.
ForgeProbe.probes, ForgeProbe.shows, ForgeProbe.note, ForgeProbe.arrives = probes, shows, note, arrives

-- What an asset needs in memory before it can be shown.
local LOAD <const> = {
    car = { RequestModel, HasModelLoaded }, prop = { RequestModel, HasModelLoaded }, ped = { RequestModel, HasModelLoaded },
    anim = { RequestAnimDict, HasAnimDictLoaded, DoesAnimDictExist }, effect = { RequestNamedPtfxAsset, HasNamedPtfxAssetLoaded },
}

-- Puts an asset in front of the player and leaves it there until the next one or `clean`.
---@param entry table
---@param film boolean? a camera looks at it, for a picture
---@return boolean shown
function ForgeProbe.show(entry, film)
    take(entry)
    if not shows[entry.kind] then return false end
    ForgeProbe.clean()
    arrive()
    local need = LOAD[entry.kind]
    if need then
        local key = need[1] == RequestModel and model or name
        if key == model and not IsModelInCdimage(model) or need[3] and not need[3](name) then return false end
        need[1](key)
        local from = GetGameTimer()
        while not need[2](key) do
            if GetGameTimer() - from > LOAD_MS then return false end
            Wait(50)
        end
    end
    shows[entry.kind](entry)
    FreezeEntityPosition(PlayerPedId(), false)
    if film then
        if made then
            filmed(made, GetEntityModel(made))
        elseif entry.coords then
            film_place(entry)
        elseif entry.kind == 'weapon' or entry.kind == 'anim' then
            filmed(PlayerPedId(), GetEntityModel(PlayerPedId()))
        end
    end
    return true
end

AddEventHandler('onResourceStop', function(stopped)
    if stopped == GetCurrentResourceName() then ForgeProbe.clean() end
end)
