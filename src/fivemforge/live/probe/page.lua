-- The page of the probe: a sample of its own (does a page load, answer and lie over the game?) and the one that takes the pictures.
local waiting = {} ---@type table<integer, promise>
local count = 0

---@param message table
---@param seconds number
---@return table? answer
local function ask(message, seconds)
    count = count + 1
    local id, done = count, promise.new()
    waiting[id] = done
    message.id, message.page = id, GetCurrentResourceName()
    if message.shot then message.shot = id end -- shot.js answers with this number
    SendNUIMessage(message)
    SetTimeout(math.floor(seconds * 1000), function()
        if not waiting[id] then return end
        waiting[id] = nil
        done:resolve(false)
    end)
    return Citizen.Await(done) or nil
end

---@param name string
local function answers(name)
    RegisterNUICallback(name, function(data, cb)
        cb('ok')
        local done = type(data) == 'table' and waiting[data.id]
        if not done then return end
        waiting[data.id] = nil
        done:resolve(data)
    end)
end
answers('page')
answers('shot')

function ForgeProbe.probes.page()
    local note = ForgeProbe.note
    local r = ask({ measure = true }, 8.0)
    if not note('the page answers', r) or not r then return end
    note('browser', type(r.browser) == 'number', ('Chromium %s'):format(r.browser))
    note('covers the screen', (r.width or 0) > 600 and (r.height or 0) > 400, ('%s x %s'):format(r.width, r.height))
    note('loads its picture', r.picture)
    note('sees the game', r.view, r.why)
end

function ForgeProbe.shows.page() SendNUIMessage({ card = true }) end

local clean = ForgeProbe.clean
function ForgeProbe.clean()
    clean()
    SendNUIMessage({ card = false })
end

-- What the player sees, as base64 of a jpg.
---@return string?
function ForgeProbe.picture()
    local r = ask({ shot = true, width = 1280, quality = 0.8 }, 14.0)
    return r and type(r.image) == 'string' and r.image:match('^data:image/jpeg;base64,(.+)$') or nil
end
