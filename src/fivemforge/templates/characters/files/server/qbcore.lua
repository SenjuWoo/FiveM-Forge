-- qb-core loads, saves and deletes characters. This file adds what it leaves to the character screen: whose they are, how many, starter items.
Core = {}

local QBCore = exports['qb-core']:GetCoreObject()

---@return string? problem why this resource must not take charge
function Core.problem()
    if GetResourceState('qb-multicharacter') == 'started' then
        return 'qb-multicharacter shows a selection too. Remove it from server.cfg, and qb-spawn with it.'
    end
end

---@return boolean
local function hasEditor()
    return GetResourceState('illenium-appearance') == 'started' or GetResourceState('qb-clothing') == 'started'
end

---@param src integer
---@return table[] characters as the page shows them
function Core.list(src)
    local list = {}
    for i, row in ipairs(MySQL.query.await([[
        SELECT citizenid, cid, charinfo, job, UNIX_TIMESTAMP(last_updated) AS last_updated FROM players WHERE license = ? ORDER BY cid
    ]], { QBCore.Functions.GetIdentifier(src, 'license') })) do
        local info, job = json.decode(row.charinfo), json.decode(row.job)
        list[i] = {
            id = row.citizenid,
            cid = row.cid,
            name = ('%s %s'):format(info.firstname, info.lastname),
            gender = info.gender == 1 and 'female' or 'male',
            born = info.birthdate,
            job = job.label,
            lastPlayed = row.last_updated,
        }
    end
    return list
end

---@param id string
---@return string|false model
---@return table? look
function Core.look(id)
    local row = hasEditor() and MySQL.single.await('SELECT model, skin FROM playerskins WHERE citizenid = ? AND active = 1', { id })
    if not row then return false end
    return row.model, json.decode(row.skin)
end

---@param src integer
---@param id string one of the player's own
---@return boolean ok
---@return string? reason
function Core.play(src, id)
    if QBCore.Functions.GetPlayerByCitizenId(id) then return false, 'in_use' end
    if not QBCore.Player.Login(src, id) then return false, 'refused' end
    QBCore.Commands.Refresh(src)
    return true
end

---@param src integer
---@param citizenid string
---@param info table
local function giveStarterItems(src, citizenid, info)
    if GetResourceState('qb-inventory') ~= 'started' then return end

    local papers = {
        id_card = {
            citizenid = citizenid,
            firstname = info.firstname,
            lastname = info.lastname,
            birthdate = info.birthdate,
            gender = info.gender,
            nationality = info.nationality,
        },
        driver_license = { firstname = info.firstname, lastname = info.lastname, birthdate = info.birthdate, type = 'Class C Driver License' },
    }
    for _, starter in pairs(QBCore.Shared.StarterItems) do
        exports['qb-inventory']:AddItem(src, starter.item, starter.amount, false, papers[starter.item] or {}, 'starter items')
    end
end

---@param src integer
---@param data table checked by Input.character
---@return boolean ok
---@return string? reason
function Core.create(src, data)
    local taken, cid = {}, 1
    for _, character in ipairs(Core.list(src)) do taken[character.cid] = true end
    while taken[cid] do cid = cid + 1 end

    local info = {
        firstname = data.firstName,
        lastname = data.lastName,
        birthdate = data.birthDate,
        nationality = data.nationality,
        gender = data.gender == 'female' and 1 or 0,
    }
    if not QBCore.Player.Login(src, false, { cid = cid, charinfo = info }) then return false, 'other' end

    QBCore.Commands.Refresh(src)
    giveStarterItems(src, QBCore.Functions.GetPlayer(src).PlayerData.citizenid, info)
    return true
end

---@param src integer
---@param id string one of the player's own
---@return boolean ok
---@return string? reason
function Core.delete(src, id)
    if QBCore.Functions.GetPlayerByCitizenId(id) then return false, 'in_use' end

    QBCore.Player.DeleteCharacter(src, id) -- tells nobody whether it worked
    for _ = 1, 20 do
        Wait(100)
        if not MySQL.scalar.await('SELECT 1 FROM players WHERE citizenid = ?', { id }) then return true end
    end
    print(('^1%s: qb-core did not delete %s. One of the tables in qb-core/server/player.lua (playertables) is missing in the database.^7')
        :format(GetCurrentResourceName(), id))
    return false, 'other'
end

---@param src integer
---@return { id: string, gender: 'male'|'female', job: string, position: vector4? }?
function Core.character(src)
    local player = QBCore.Functions.GetPlayer(src)
    if not player then return nil end

    local data = player.PlayerData
    local at = data.position
    return {
        id = data.citizenid,
        gender = data.charinfo.gender == 1 and 'female' or 'male',
        job = data.job.name,
        position = at and vec4(at.x, at.y, at.z, at.w or 0.0),
    }
end

---@param src integer
---@param bucket integer
function Core.setBucket(src, bucket) QBCore.Functions.SetPlayerBucket(src, bucket) end

---@param character table
---@return boolean undressed true when the editor has to open
function Core.isUndressed(character)
    return hasEditor() and not MySQL.scalar.await('SELECT 1 FROM playerskins WHERE citizenid = ? AND active = 1', { character.id })
end

---@param src integer
function Core.logout(src) QBCore.Player.Logout(src) end
