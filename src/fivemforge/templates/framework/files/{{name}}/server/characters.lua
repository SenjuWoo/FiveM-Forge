Characters = {}

local creating = lib.hook:new('characterCreate', function() return true end)
local LETTERS = 'ABCDEFGHJKLMNPQRSTUVWXYZ23456789' -- without the ones that look alike

local function newPublicId()
    local id = {}
    for i = 1, 8 do
        local at = math.random(#LETTERS)
        id[i] = LETTERS:sub(at, at)
    end
    return table.concat(id)
end

local function cleanName(value)
    if type(value) ~= 'string' or #value > 200 then return nil end
    value = value:gsub('%s+', ' '):gsub('^ ', ''):gsub(' $', '')
    local length = utf8.len(value)
    if not length or length < Config.NameLength.min or length > Config.NameLength.max then return nil end
    return value:match("^[%a\128-\255][%a\128-\255' %-]*$")
end

local function cleanDate(value)
    if type(value) ~= 'string' then return nil end
    local year, month, day = value:match('^(%d%d%d%d)%-(%d%d)%-(%d%d)$')
    year, month, day = tonumber(year), tonumber(month), tonumber(day)
    if not year or year < Config.BirthYears.min or year > Config.BirthYears.max then return nil end

    local leap = year % 4 == 0 and (year % 100 ~= 0 or year % 400 == 0)
    local days = { 31, leap and 29 or 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31 }
    return days[month] and day >= 1 and day <= days[month] and value or nil
end

---@param userId integer
---@param input any straight from a client
---@return string|false publicId
---@return string? reason
function Characters.create(userId, input)
    if type(input) ~= 'table' then return false, 'bad_name' end
    local data = {
        firstName = cleanName(input.firstName),
        lastName = cleanName(input.lastName),
        birthDate = cleanDate(input.birthDate),
        gender = (input.gender == 'male' or input.gender == 'female') and input.gender,
    }
    if not data.firstName or not data.lastName then return false, 'bad_name' end
    if not data.birthDate then return false, 'bad_birth_date' end
    if not data.gender then return false, 'bad_gender' end

    local hook <close> = creating:dispatch({ userId = userId, data = data })
    if not hook.ok then return false, 'refused' end

    local id, reason = Locked({ 'user:' .. userId }, function()
        if #Db.characters(userId) >= Config.Slots then return false, 'no_slot' end
        local publicId = newPublicId()
        if not Db.createCharacter(userId, publicId, data) then return false, 'error' end
        return publicId
    end)
    hook.ok = id ~= false
    return id, reason
end

---@param charId integer
---@return table
function Characters.load(charId)
    local character = Db.character(charId)
    character.name = ('%s %s'):format(character.firstName, character.lastName)
    character.metadata = json.decode(character.metadata or '{}')
    character.position = character.x and vec4(character.x, character.y, character.z, character.heading) or Config.FirstSpawn
    character.principals = {}

    local saved = json.decode(character.statuses or '{}')
    character.statuses = {}
    for name, status in pairs(Config.Statuses) do character.statuses[name] = saved[name] or status.start end

    Groups.load(character)
    return character
end

---@param src integer
---@param character table
function Characters.updatePosition(src, character)
    local ped = GetPlayerPed(src)
    if ped == 0 or not character.spawned then return end -- until then the ped stands where the player chose the character

    local coords = GetEntityCoords(ped)
    character.position = vec4(coords.x, coords.y, coords.z, GetEntityHeading(ped))
end

---What the player itself and other resources get to see: a copy with plain values.
function Characters.describe(character)
    local accounts, metadata = {}, {}
    for kind in pairs(character.accounts) do accounts[kind] = Money.balance(character, kind) end
    for key in pairs(Config.PublicMetadata) do metadata[key] = character.metadata[key] end

    return {
        publicId = character.publicId,
        name = character.name,
        firstName = character.firstName,
        lastName = character.lastName,
        birthDate = character.birthDate,
        gender = character.gender,
        groups = Groups.of(character),
        accounts = accounts,
        statuses = lib.table.deepclone(character.statuses),
        metadata = metadata,
    }
end

---@param character table
---@param key string
---@param value any nil removes it
function Characters.setMetadata(character, key, value)
    character.metadata[key] = value
    if Config.PublicMetadata[key] then Player(character.source).state:set(key, value, true) end
end
