Groups = {}

local registered = {} ---@type table<string, table>
local changing = lib.hook:new('groupChange', function() return true end)

local function principal(name, grade) return ('group.%s:%d'):format(name, grade) end

---Adds a job or gang. The same call again replaces it, so the resource that brings it may restart.
---@param name string
---@param definition { label: string, type: string, account: boolean?, grades: { label: string, permissions: string[]? }[] }
function Groups.register(name, definition)
    assert(type(name) == 'string' and name:match('^[%l%d_]+$') and #name <= 50, 'a group name has lower-case letters, digits and _')
    assert(name ~= 'admin' and name ~= 'moderator', name .. ' is a staff principal in most server.cfg files')
    assert(type(definition.label) == 'string' and type(definition.type) == 'string', 'a group needs a label and a type')
    assert(type(definition.grades) == 'table' and definition.grades[1], 'a group needs grades, counted from 1')

    local group = { label = definition.label, type = definition.type, account = definition.account == true, grades = {} }
    local known = registered[name] and #registered[name].grades or 0
    local permissions = {}
    for grade, entry in ipairs(definition.grades) do
        for _, permission in ipairs(entry.permissions or {}) do permissions[permission] = true end
        group.grades[grade] = { label = entry.label, permissions = lib.table.deepclone(permissions) }
        if grade > known then lib.addPrincipal(principal(name, grade), grade == 1 and 'group.' .. name or principal(name, grade - 1)) end
    end

    registered[name] = group
    if Ready then Groups.start() end
end

---Opens the accounts of the groups, and gives players the groups that were registered after they came.
function Groups.start()
    for name, group in pairs(registered) do
        if group.account then Money.openGroup(name) end
    end

    for src, character in pairs(Session.all()) do
        local isNew = false
        for _, name in ipairs(character.unknownGroups) do isNew = isNew or registered[name] ~= nil end
        if isNew then
            Locked({ 'character:' .. character.id }, Groups.load, character)
            Groups.grant(character)
            Session.publish(src)
        end
    end
end

---@param name string
---@return { label: string, type: string, account: boolean, grades: { label: string, permissions: table<string, boolean> }[] }?
function Groups.info(name) return registered[name] end

---@param name string
---@return boolean
function Groups.hasAccount(name) return registered[name] ~= nil and registered[name].account end

---Reads the groups of a character. A group nobody registered stays in the database until its resource is back.
function Groups.load(character)
    local groups, unknown = {}, {}
    for _, row in ipairs(Db.groups(character.id)) do
        local group = registered[row.name]
        if group then
            groups[row.name] = { grade = math.min(row.grade, #group.grades), active = row.active == 1 or row.active == true }
        else
            unknown[#unknown + 1] = row.name
        end
    end
    character.groups, character.unknownGroups = groups, unknown
end

---Mirrors the groups as principals: IsPlayerAceAllowed, lib.addCommand{ restricted } and txAdmin know them then.
function Groups.grant(character)
    Groups.revoke(character)
    for name, member in pairs(character.groups) do
        character.principals[name] = principal(name, member.grade)
        lib.addPrincipal(character.source, character.principals[name])
    end
end

function Groups.revoke(character)
    for _, parent in pairs(character.principals) do lib.removePrincipal(character.source, parent) end
    character.principals = {}
end

---@return table<string, { label: string, type: string, grade: integer, gradeLabel: string, active: boolean }>
function Groups.of(character)
    local list = {}
    for name, member in pairs(character.groups) do
        local group = registered[name]
        list[name] = { label = group.label, type = group.type, grade = member.grade, gradeLabel = group.grades[member.grade].label, active = member.active }
    end
    return list
end

---@param charId integer also a character that is not in the game
---@param name string
---@param grade integer 0 leaves the group
---@return boolean ok
---@return string? reason
function Groups.set(charId, name, grade)
    local group = registered[name]
    if not group then return false, 'unknown_group' end
    if grade ~= 0 and not group.grades[grade] then return false, 'unknown_grade' end

    local hook <close> = changing:dispatch({ charId = charId, group = name, grade = grade })
    if not hook.ok then return false, 'refused' end

    local character, old
    local ok, reason = Locked({ 'character:' .. charId }, function()
        character = Session.byId(charId)
        old = character and character.groups[name]
        Db.setGroup(charId, name, grade)
        if character then
            character.groups[name] = grade > 0 and { grade = grade, active = old ~= nil and old.active } or nil
        end
        return true
    end)
    hook.ok = ok
    if not ok or not character then return ok, reason end

    Groups.grant(character)
    Session.publish(character.source)
    TriggerEvent('{{name}}:groupChanged', character.source, name, grade, old and old.grade or 0)
    return true
end

---On or off duty. A character is active in one group of each type at most.
---@param character table
---@param name string
---@param active boolean
---@return boolean ok
---@return string? reason
function Groups.setActive(character, name, active)
    local member = character.groups[name]
    if not member then return false, 'not_a_member' end
    if member.active == active then return true end

    local changed = { [name] = active }
    for other, entry in pairs(character.groups) do
        if active and other ~= name and entry.active and registered[other].type == registered[name].type then changed[other] = false end
    end

    local ok, reason = Locked({ 'character:' .. character.id }, function()
        for group, value in pairs(changed) do
            Db.setGroupActive(character.id, group, value)
            if character.groups[group] then character.groups[group].active = value end
        end
        return true
    end)
    if not ok then return false, reason end

    Session.publish(character.source)
    for group, value in pairs(changed) do TriggerEvent('{{name}}:dutyChanged', character.source, group, value) end
    return true
end

---@return boolean
function Groups.hasPermission(character, name, permission)
    local member = character.groups[name]
    return member ~= nil and registered[name].grades[member.grade].permissions[permission] == true
end

---@param name string
---@return integer players who are active in the group
function Groups.countActive(name)
    local count = 0
    for _, character in pairs(Session.all()) do
        if character.groups[name] and character.groups[name].active then count = count + 1 end
    end
    return count
end

for name, definition in pairs(Config.Groups) do Groups.register(name, definition) end
