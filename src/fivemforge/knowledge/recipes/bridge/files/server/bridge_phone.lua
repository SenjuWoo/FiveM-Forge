---@param src integer
---@return table? playerData
local function character(src)
    local player = exports['qb-core']:GetCoreObject().Functions.GetPlayer(src)
    return player and player.PlayerData
end

---@type BridgeScript[]
local numbers = {
    { 'lb-phone', function(src) return exports['lb-phone']:GetEquippedPhoneNumber(src) end },
    { 'qs-smartphone', function(src) return exports['qs-smartphone']:GetCurrentPhoneNumber(src) end },
    { 'npwd', function(src)
        local owner = exports.npwd:getPlayerData({ source = src })
        return owner and owner.phoneNumber
    end },
    { 'qb-phone', function(src)
        local data = character(src)
        return data and data.charinfo.phone
    end },
}

---@type BridgeScript[]
local mails = {
    { 'lb-phone', function(src, mail)
        local number = exports['lb-phone']:GetEquippedPhoneNumber(src)
        local address = number and exports['lb-phone']:GetEmailAddress(number)
        if not address then return false end
        return (exports['lb-phone']:SendMail({ to = address, sender = mail.sender, subject = mail.subject, message = mail.message }))
    end },
    { 'qs-smartphone', function(src, mail) return (exports['qs-smartphone']:SendMail(src, mail.subject, mail.message, mail.sender)) end },
    { 'npwd', function() return false end }, -- has no call for mails
    { 'qb-phone', function(src, mail)
        local data = character(src)
        if not data then return false end
        exports['qb-phone']:sendNewMailToOffline(data.citizenid, { sender = mail.sender, subject = mail.subject, message = mail.message })
    end },
}

---@type BridgeScript[]
local notifications = {
    { 'lb-phone', function(src, title, text) exports['lb-phone']:SendNotification(src, { title = title, content = text }) end },
    { 'qs-smartphone', function(src, title, text)
        return (exports['qs-smartphone']:sendPhoneNotification(src, { title = title, text = text }))
    end },
    { 'npwd', function() return false end }, -- its clients can, its server has no call
    { 'qb-phone', function() return false end },
}

---@param src integer
---@return string? number nil without a phone script, and for a player without a phone
function Bridge.phoneNumber(src)
    local _, number = Bridge.call('phone', numbers, src)
    return number and tostring(number) or nil
end

---@param src integer
---@param mail { sender: string, subject: string, message: string }
---@return boolean sent
function Bridge.phoneMail(src, mail)
    local done, answer = Bridge.call('phone', mails, src, mail)
    return done and answer ~= false
end

---@param src integer
---@param title string
---@param text string
---@return boolean sent
function Bridge.phoneNotify(src, title, text)
    local done, answer = Bridge.call('phone', notifications, src, title, text)
    return done and answer ~= false
end
