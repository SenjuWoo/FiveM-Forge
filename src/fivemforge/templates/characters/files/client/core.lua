-- Talks to the side that owns the characters. The page and the scene know only these functions.
Core = {}

---@class Character
---@field id string|integer
---@field name string
---@field gender 'male'|'female'
---@field born string
---@field job string? label
---@field lastPlayed integer? unix time

--@if framework=qbox
---@return Character[]? characters nil when the server did not answer
---@return integer slots
function Core.list()
    local rows, slots = lib.callback.await('qbx_core:server:getCharacters', false)
    if not rows then return nil, 0 end

    local characters = {}
    for i, row in ipairs(rows) do
        local info = row.charinfo
        characters[i] = {
            id = row.citizenid,
            name = ('%s %s'):format(info.firstname, info.lastname),
            gender = info.gender == 1 and 'female' or 'male',
            born = info.birthdate,
            job = row.job and row.job.label,
            lastPlayed = row.lastLoggedOut,
        }
    end
    return characters, slots
end

---@param id string
---@return integer? model
---@return table? look
function Core.look(id)
    local skin, model = lib.callback.await('qbx_core:server:getPreviewPedData', false, id)
    return model, skin and json.decode(skin)
end

---Makes the character and starts to play it.
---@param input table
---@return boolean ok
---@return string? reason
function Core.create(input)
    local made = lib.callback.await('qbx_core:server:createCharacter', false, {
        firstname = input.firstName,
        lastname = input.lastName,
        nationality = input.nationality,
        birthdate = input.birthDate,
        gender = input.gender == 'female' and 1 or 0,
    })
    -- When a starter item fails, the core answers nothing although the character is there. Its cards need qbx_idcard.
    return made ~= nil or lib.callback.await('{{name}}:enter', false) == 'arriving', 'refused'
end

---@param id string
---@return boolean ok
function Core.play(id)
    lib.callback.await('qbx_core:server:loadCharacter', false, id) -- answers nothing: `arrive` tells whether it worked
    return true
end

---@param id string
---@return boolean ok
---@return string? reason
function Core.delete(id)
    return lib.callback.await('qbx_core:server:deleteCharacter', false, id) == true, 'other'
end

---The player stands in the world. From here on HUD, jobs and inventory work.
function Core.entered()
    TriggerServerEvent('QBCore:Server:OnPlayerLoaded')
    TriggerEvent('QBCore:Client:OnPlayerLoaded')
end

---@param fn fun() runs when the player goes back to the selection
function Core.onLogout(fn)
    RegisterNetEvent('qbx_core:client:playerLoggedOut', fn)
end
--@else
---@return Character[]? characters nil when the server did not answer
---@return integer slots
function Core.list()
    return lib.callback.await('{{name}}:list', false) or nil, Config.Slots
end

---@param id string|integer
---@return integer? model
---@return table? look
function Core.look(id)
--@if framework=qbcore
    local model, look = lib.callback.await('{{name}}:look', false, id)
    return model and (tonumber(model) or joaat(model)), look
--@else
    local look = lib.callback.await('{{name}}:look', false, id)
    return nil, look or nil -- the model follows from the gender
--@end
end

---Makes the character and starts to play it.
---@param input table
---@return boolean ok
---@return string? reason
function Core.create(input) return lib.callback.await('{{name}}:create', false, input) end

---@param id string|integer
---@return boolean ok
---@return string? reason
function Core.play(id) return lib.callback.await('{{name}}:play', false, id) end

---@param id string|integer
---@return boolean ok
---@return string? reason
function Core.delete(id) return lib.callback.await('{{name}}:delete', false, id) end

--@if framework=qbcore
---The player stands in the world. From here on HUD, jobs and inventory work.
function Core.entered()
    -- qb-core answers with QBCore:Client:OnPlayerLoaded. Triggering that here too would load everything twice.
    TriggerServerEvent('QBCore:Server:OnPlayerLoaded')
    local stop = GetGameTimer() + 5000
    while not LocalPlayer.state.isLoggedIn and GetGameTimer() < stop do Wait(50) end
end

---@param fn fun() runs when the player goes back to the selection
function Core.onLogout(fn)
    RegisterNetEvent('QBCore:Client:OnPlayerUnload', fn)
end
--@else
---The player stands in the world. From here on other scripts may work with the character.
function Core.entered()
    TriggerEvent('{{name}}:client:entered')
end

---@param fn fun() runs when the player goes back to the selection
function Core.onLogout(fn)
    RegisterNetEvent('{{name}}:client:loggedOut', fn)
end
--@end
--@end
