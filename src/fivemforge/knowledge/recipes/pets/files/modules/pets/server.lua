-- One pet for each character. It exists only while its owner called it.
local SAVED <const> = 'pet:'
local kinds = {} ---@type table<string, table>
for _, kind in ipairs(Config.Pets.kinds) do kinds[kind.id] = kind end

local out = {} ---@type table<integer, { ped: integer?, sits: boolean }>

---@param src integer
---@return { kind: string, name: string? }?
local function petOf(src)
    local pet = json.decode(GetResourceKvpString(SAVED .. Framework.charId(src)) or 'null')
    return pet and kinds[pet.kind] and pet or nil
end

---@param src integer
local function home(src)
    if out[src] and out[src].ped then Peds.remove(out[src].ped) end
    out[src] = nil
end

---@param src integer
---@param pet table
---@return string? why
local function call(src, pet)
    if out[src] then return end
    out[src] = { sits = false }
    local at = GetEntityCoords(GetPlayerPed(src))
    local ped = Peds.make(kinds[pet.kind].model, vector4(at.x + 1.5, at.y, at.z, 0.0), { kind = 'follow', who = src, run = true }, GetPlayerRoutingBucket(src))
    if not ped then
        out[src] = nil
        return locale('pet_far')
    end
    if not out[src] then return Peds.remove(ped) end -- the owner left while it came
    out[src].ped = ped
end

---@param src integer
---@return table
local function window(src)
    local pet, rows = petOf(src), {}
    if not pet then
        for i, kind in ipairs(Config.Pets.kinds) do rows[i] = { id = 'adopt:' .. kind.id, title = locale(kind.label), plate = ('$%d'):format(kind.price), button = locale('pet_adopt') } end
        return { title = locale('pet_title'), text = locale('pet_choose'), rows = rows }
    end
    local mine = out[src]
    if mine then
        rows[1] = { id = mine.sits and 'come' or 'sit', button = locale(mine.sits and 'pet_come' or 'pet_sit') }
        rows[2] = { id = 'home', button = locale('pet_home') }
    else
        rows[1] = { id = 'call', button = locale('pet_call'), tone = 'go' }
    end
    rows[#rows + 1] = { id = 'name', title = locale('pet_name'), button = locale('pet_name'), ask = { text = true, max = 20 } }
    rows[#rows + 1] = { id = 'leave', button = locale('pet_leave'), tone = 'stop' }
    return { title = pet.name or locale(kinds[pet.kind].label), rows = rows }
end

---@param src integer
---@param picked string
---@param value any
---@return string? why
local function act(src, picked, value)
    local key, pet = SAVED .. Framework.charId(src), petOf(src)
    local kind = kinds[picked:match('^adopt:(.+)$') or '']
    if kind and not pet then
        local ok, why = Reward.take(src, { cash = kind.price }, 'pet')
        if not ok then return why end
        SetResourceKvp(key, json.encode({ kind = kind.id }))
        return
    end
    if not pet then return end
    local mine = out[src]
    if picked == 'call' then return call(src, pet) end
    if picked == 'home' then return home(src) end
    if picked == 'name' then
        pet.name = value
        SetResourceKvp(key, json.encode(pet))
    elseif picked == 'leave' then
        home(src)
        DeleteResourceKvp(key)
    elseif mine and Peds.alive(mine.ped) and (picked == 'sit' or picked == 'come') then
        mine.sits = picked == 'sit'
        Peds.order(mine.ped, mine.sits and { kind = 'stay', anim = kinds[pet.kind].sit } or { kind = 'follow', who = src, run = true })
    end
end

RegisterCommand(Config.Pets.command, function(src)
    if src == 0 or not Framework.charId(src) then return end
    if out[src] and out[src].ped and not Peds.alive(out[src].ped) then home(src) end -- it died or the game removed it
    Menu.show(src, window(src), function(_, picked, value)
        if not Framework.charId(src) then return nil end
        local why = act(src, tostring(picked), value)
        return window(src), why
    end)
end, false)

Framework.onLeave(home)
