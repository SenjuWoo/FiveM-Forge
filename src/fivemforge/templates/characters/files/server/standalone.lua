-- Characters in a table of this resource, for servers without a framework.
Core = {}

---@class Person
---@field id integer
---@field firstName string
---@field lastName string
---@field birthDate string
---@field gender 'male'|'female'
---@field position vector4? nil until the character was in the world
---@field dressed boolean

local OTHERS <const> = { 'es_extended', 'qb-core', 'qbx_core', 'ox_core', 'ND_Core', 'basic-gamemode' } -- they spawn players themselves
local STATE <const> = '{{name}}:id' -- in the state of a player, so that a restart of this resource finds who is in the game
local PARTS <const> = { 'headBlend', 'faceFeatures', 'headOverlays', 'components', 'props', 'hair', 'tattoos', 'eyeColor' }

local ready = false
local active = {} ---@type table<integer, Person>

---@return string? problem why this resource must not take charge
function Core.problem()
    for _, name in ipairs(OTHERS) do
        if GetResourceState(name) == 'started' then return ('%s spawns the players of this server. Remove one of the two from server.cfg.'):format(name) end
    end
end

---@return boolean
function Core.isReady() return ready end

---@param src integer
---@return string? licence
---@return string? cfx the Cfx.re account
local function identity(src)
    return GetPlayerIdentifierByType(src, 'license2') or GetPlayerIdentifierByType(src, 'license'), GetPlayerIdentifierByType(src, 'fivem')
end

---@param src integer
---@return table[] characters as the page shows them
function Core.list(src)
    local licence, cfx = identity(src)
    if not licence then return {} end
    -- A licence can change since June 2026, the Cfx.re account stays. Its characters move to the new licence.
    if cfx then MySQL.update.await('UPDATE {{ident}}_people SET licence = ? WHERE cfx = ? AND licence <> ?', { licence, cfx, licence }) end

    local list = {}
    for i, row in ipairs(MySQL.query.await([[
        SELECT id, first_name, last_name, birth_date, gender, UNIX_TIMESTAMP(last_played) AS last_played
        FROM {{ident}}_people WHERE licence = ? ORDER BY id
    ]], { licence })) do
        list[i] = {
            id = row.id,
            name = ('%s %s'):format(row.first_name, row.last_name),
            gender = row.gender,
            born = row.birth_date,
            lastPlayed = row.last_played,
        }
    end
    return list
end

---@param id integer
---@return table|false look
function Core.look(id)
    local look = MySQL.scalar.await('SELECT look FROM {{ident}}_people WHERE id = ?', { id })
    return look and json.decode(look) or false
end

---@param id integer
---@return boolean played by somebody, perhaps on a second client with the same licence
local function isPlayed(id)
    for _, person in pairs(active) do
        if person.id == id then return true end
    end
    return false
end

---@param src integer
---@param id integer one of the player's own
---@return boolean ok
---@return string? reason
function Core.play(src, id)
    local row = MySQL.single.await([[
        SELECT first_name, last_name, birth_date, gender, x, y, z, heading, look IS NOT NULL AS dressed FROM {{ident}}_people WHERE id = ?
    ]], { id })
    if not row or active[src] or not GetPlayerName(src) then return false, 'refused' end
    if isPlayed(id) then return false, 'in_use' end

    active[src] = {
        id = id,
        firstName = row.first_name,
        lastName = row.last_name,
        birthDate = row.birth_date,
        gender = row.gender,
        position = row.x and vec4(row.x, row.y, row.z, row.heading) or nil,
        dressed = row.dressed == 1 or row.dressed == true,
    }
    local _, cfx = identity(src)
    MySQL.update('UPDATE {{ident}}_people SET last_played = CURRENT_TIMESTAMP, cfx = COALESCE(?, cfx) WHERE id = ?', { cfx, id })
    return true
end

---@param src integer
---@param data table checked by Input.character
---@return boolean ok
---@return string? reason
function Core.create(src, data)
    local licence, cfx = identity(src)
    if not licence then return false, 'refused' end

    local id = MySQL.insert.await(
        'INSERT INTO {{ident}}_people (licence, cfx, first_name, last_name, birth_date, gender) VALUES (?, ?, ?, ?, ?, ?)',
        { licence, cfx, data.firstName, data.lastName, data.birthDate, data.gender }
    )
    return Core.play(src, id)
end

---@param id integer one of the player's own
---@return boolean ok
---@return string? reason
function Core.delete(_, id)
    if isPlayed(id) then return false, 'in_use' end
    return MySQL.update.await('DELETE FROM {{ident}}_people WHERE id = ?', { id }) == 1
end

---@param src integer
---@return Person?
function Core.character(src) return active[src] end

---@param src integer
---@param bucket integer
function Core.setBucket(src, bucket) SetPlayerRoutingBucket(src, bucket) end

---@param person Person
---@return boolean undressed true when the editor has to open
function Core.isUndressed(person)
    return not person.dressed and GetResourceState(Config.Editor) == 'started'
end

---The look of a new character, once. Which body it is was decided by the server.
RegisterNetEvent('{{name}}:dress', function(look)
    local src = source
    local person = Entry.isWaiting(src) and active[src]
    if not person or person.dressed or type(look) ~= 'table' then return end

    local kept = {}
    for _, part in ipairs(PARTS) do kept[part] = look[part] end
    local text = json.encode(kept)
    if #text > 60000 then return end

    person.dressed = true
    MySQL.update('UPDATE {{ident}}_people SET look = ? WHERE id = ?', { text, person.id })
end)

---@param src integer
---@param at vector4
function Core.entered(src, at)
    local person = active[src]
    person.position = at
    Player(src).state:set(STATE, person.id, false)
    TriggerEvent('{{name}}:entered', src, person.id)
end

---@param src integer
local function leave(src)
    local person = active[src]
    if not person then return end

    active[src] = nil
    if not person.position then return end -- never was in the world
    if not Entry.isWaiting(src) then TriggerEvent('{{name}}:left', src, person.id) end

    local ped = GetPlayerPed(src)
    local coords = ped ~= 0 and GetEntityCoords(ped) or person.position.xyz
    local at = #(coords - Config.Scene.Ped.xyz) > 3.0 and vec4(coords.x, coords.y, coords.z, GetEntityHeading(ped)) or person.position
    MySQL.update('UPDATE {{ident}}_people SET x = ?, y = ?, z = ?, heading = ? WHERE id = ?', { at.x, at.y, at.z, at.w, person.id })
end

---@param src integer
function Core.logout(src)
    leave(src)
    Player(src).state:set(STATE, nil, false)
    TriggerClientEvent('{{name}}:client:loggedOut', src)
end

AddEventHandler('playerDropped', function() leave(source) end)

AddEventHandler('onResourceStop', function(resource)
    if resource ~= GetCurrentResourceName() then return end
    for src in pairs(active) do leave(src) end
end)

---@param src integer
---@return Person? character nil while the player chooses
exports('getCharacter', function(src)
    return not Entry.isWaiting(src) and active[src] or nil
end)

---@param src integer
exports('logout', function(src)
    if active[src] and not Entry.isWaiting(src) then Core.logout(src) end
end)

MySQL.ready(function()
    MySQL.query.await([[
        CREATE TABLE IF NOT EXISTS {{ident}}_people (
            id INT UNSIGNED NOT NULL AUTO_INCREMENT PRIMARY KEY,
            licence VARCHAR(80) NOT NULL,
            cfx VARCHAR(80) NULL COMMENT 'Cfx.re account',
            first_name VARCHAR(80) NOT NULL,
            last_name VARCHAR(80) NOT NULL,
            birth_date CHAR(10) NOT NULL,
            gender VARCHAR(6) NOT NULL,
            look MEDIUMTEXT NULL,
            x FLOAT NULL,
            y FLOAT NULL,
            z FLOAT NULL,
            heading FLOAT NULL,
            created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
            last_played TIMESTAMP NULL,
            KEY idx_licence (licence),
            KEY idx_cfx (cfx)
        ) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4
    ]])
    for _, player in ipairs(GetPlayers()) do
        local src = tonumber(player) --[[@as integer]]
        local id = Player(src).state[STATE]
        for _, character in ipairs(id and Core.list(src) or {}) do
            if character.id == id then Core.play(src, id) end
        end
    end
    ready = true
end)
