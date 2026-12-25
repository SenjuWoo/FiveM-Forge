Save = {}

---The last save of a character. It holds the character until the database took it: a player who comes back in the
---meantime waits for it and never loads old data.
function Save.last(character)
    Locked({ 'character:' .. character.id }, function()
        while true do
            local ok, err = pcall(Db.saveCharacters, { character })
            if ok then return end
            print(('^1%s could not be saved, next try in 5 seconds: %s^7'):format(character.name, err))
            Wait(5000)
        end
    end)
end

local function active()
    local characters, keys = {}, {}
    for src, character in pairs(Session.all()) do
        Characters.updatePosition(src, character)
        characters[#characters + 1], keys[#keys + 1] = character, 'character:' .. character.id
    end
    return characters, keys
end

function Save.all()
    local characters, keys = active()
    if characters[1] then Locked(keys, Db.saveCharacters, characters) end
end

CreateThread(function()
    while true do
        Wait(Config.SaveMinutes * 60000)
        Save.all()
    end
end)

AddEventHandler('txAdmin:events:scheduledRestart', function(data)
    if data.secondsRemaining == 60 then Save.all() end
end)

AddEventHandler('txAdmin:events:serverShuttingDown', function()
    Session.closed = true
    Save.all()
end)

AddEventHandler('onResourceStop', function(resource)
    if resource ~= GetCurrentResourceName() then return end
    local characters = active()
    if characters[1] then Db.saveCharactersNow(characters) end
    for _, character in ipairs(characters) do Groups.revoke(character) end
end)
