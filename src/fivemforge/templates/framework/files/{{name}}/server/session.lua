--[[
    One state per player: selecting -> loading -> active -> saving -> selecting again, or gone.
    The state changes before the first wait, so a second click or a second event finds the door closed.
]]
Session = { closed = false }

local BUCKET = 10000 -- a player who chooses a character is alone in routing bucket 10000 + id

local sessions = {} ---@type table<integer, { userId: integer, state: string, character: table? }>
local byId = {} ---@type table<integer, table> characters whose accounts are in memory

---@param src integer
---@return { userId: integer, state: string }?
function Session.get(src) return sessions[src] end

---@param src integer
---@return table? character while it is in the game
function Session.character(src)
    local session = sessions[src]
    return session and session.state == 'active' and session.character or nil
end

---@return table<integer, table> server id -> character
function Session.all()
    local list = {}
    for src, session in pairs(sessions) do
        if session.state == 'active' then list[src] = session.character end
    end
    return list
end

---@param charId integer
---@return table? character
function Session.byId(charId) return byId[charId] end

local function isolate(src)
    SetRoutingBucketPopulationEnabled(BUCKET + src, false)
    SetPlayerRoutingBucket(src, BUCKET + src)
end

---@param src integer
---@param userId integer
function Session.open(src, userId)
    for other, session in pairs(sessions) do -- after a crash the old connection may still be there
        if session.userId == userId and other ~= src then DropPlayer(other, locale('joined_elsewhere')) end
    end
    sessions[src] = { userId = userId, state = 'selecting' }
end

---Tells everybody what may be public, and the player about the own groups.
---@param src integer
function Session.publish(src)
    local character = Session.character(src)
    if not character then return end

    local groups, job = Groups.of(character), nil
    for name, group in pairs(groups) do
        if group.type == 'job' and group.active then job = { name = name, label = group.label, grade = group.grade, gradeLabel = group.gradeLabel } end
    end

    local state = Player(src).state
    state:set('name', character.name, true)
    state:set('job', job, true)
    TriggerClientEvent('{{name}}:client:groups', src, groups)
end

local function load(session, publicId)
    local charId, reason = Locked({ 'user:' .. session.userId }, Db.characterId, publicId, session.userId)
    if not charId then return nil, reason or 'not_found' end

    local character
    character, reason = Locked({ 'character:' .. charId }, function()
        local found = Characters.load(charId)
        Money.load(found, function() byId[charId] = found end)
        return found
    end)
    return character or nil, reason
end

---@param src integer
---@param publicId string
---@return boolean ok
---@return string? reason
function Session.activate(src, publicId)
    local session = sessions[src]
    if not session or session.state ~= 'selecting' then return false, 'bad_state' end
    session.state = 'loading'

    local character, reason = load(session, publicId)
    if sessions[src] ~= session then -- the player left while the database answered
        if character then byId[character.id] = nil end
        return false, 'gone'
    end
    if not character then
        session.state = 'selecting'
        return false, reason
    end

    character.source, session.character, session.state = src, character, 'active'
    SetPlayerRoutingBucket(src, 0)
    Groups.grant(character)
    for key in pairs(Config.PublicMetadata) do Player(src).state:set(key, character.metadata[key], true) end
    Session.publish(src)
    Db.setActiveCharacter(session.userId, character.id)
    TriggerEvent('{{name}}:characterLoaded', src, character.id)
    return true
end

---Everything that must happen before the first wait. Handlers of characterUnloading still find the character.
local function leave(src, session)
    local character = session.character
    Characters.updatePosition(src, character)
    TriggerEvent('{{name}}:characterUnloading', src, character.id)
    session.state = 'saving'
    byId[character.id] = nil
    Groups.revoke(character)
    return character
end

---Back to the selection.
---@param src integer
---@return boolean ok
---@return string? reason
function Session.logout(src)
    local session = sessions[src]
    if not session or session.state ~= 'active' then return false, 'bad_state' end

    local character = leave(src, session)
    local state = Player(src).state
    for key in pairs(Config.PublicMetadata) do state:set(key, nil, true) end
    state:set('name', nil, true)
    state:set('job', nil, true)
    isolate(src)
    TriggerClientEvent('{{name}}:client:unloaded', src)

    Save.last(character)
    TriggerEvent('{{name}}:characterUnloaded', src, character.id)
    if sessions[src] ~= session then return false, 'gone' end
    session.character, session.state = nil, 'selecting'
    Db.setActiveCharacter(session.userId, 0)
    return true
end

---After a restart of this resource everybody goes on with the character they had, where they stand.
function Session.resume()
    for _, id in ipairs(GetPlayers()) do
        local src = tonumber(id) --[[@as integer]]
        if not sessions[src] then
            local userId = Users.id(src)
            if userId then
                local publicId = Db.activeCharacter(userId)
                Session.open(src, userId) -- no wait from here to activate: the client may ask at any moment
                if publicId and Session.activate(src, publicId) then sessions[src].character.spawned = true end
            end
        end
    end
end

---What a client gets when its scripts are ready.
lib.callback.register('{{name}}:enter', function(src)
    local deadline = GetGameTimer() + 30000
    while not sessions[src] or sessions[src].state ~= 'selecting' and sessions[src].state ~= 'active' do
        if GetGameTimer() > deadline then return false end
        Wait(50)
    end

    local character = Session.character(src)
    if character then return { character = Characters.describe(character) } end

    isolate(src)
    return { characters = Db.characters(sessions[src].userId) }
end)

local function selecting(src)
    local session = sessions[src]
    return session and session.state == 'selecting' and session.userId
end

lib.callback.register('{{name}}:create', function(src, input)
    local userId = selecting(src)
    if not userId then return false, 'bad_state' end

    local id, reason = Characters.create(userId, input)
    if not id then return false, reason end
    return Db.characters(userId), id
end)

lib.callback.register('{{name}}:delete', function(src, publicId)
    local userId = selecting(src)
    if not userId or type(publicId) ~= 'string' then return false, 'bad_state' end
    if not Db.deleteCharacter(publicId, userId) then return false, 'not_found' end
    return Db.characters(userId)
end)

lib.callback.register('{{name}}:select', function(src, publicId)
    if type(publicId) ~= 'string' then return false, 'not_found' end
    local ok, reason = Session.activate(src, publicId)
    if not ok then return false, reason end

    local character = Session.character(src)
    return Characters.describe(character), character.position
end)

RegisterNetEvent('{{name}}:spawned', function()
    local character = Session.character(source)
    if character then character.spawned = true end
end)

AddEventHandler('playerDropped', function()
    local src = source
    local session = sessions[src]
    if not session then return end

    local character = session.state == 'active' and leave(src, session)
    sessions[src] = nil
    if character then
        Save.last(character)
        TriggerEvent('{{name}}:characterUnloaded', src, character.id)
    end
end)
