-- What a player may ask while choosing. The list is read by the player's own licence; an id from a client only picks from it.

---@param fn fun(src: integer, value: any): any, string?
---@return fun(src: integer, value: any): any, string?
local function oneAtATime(fn)
    return function(src, value)
        if not Guard.allow(src, 'selection', 2, 10) then return false, 'busy' end

        local ran, result, reason = Guard.exclusive('{{name}}:' .. src, function()
            if not Entry.isWaiting(src) or Core.character(src) then return false, 'refused' end
            return fn(src, value)
        end)
        if not ran then return false, 'other' end
        return result, reason
    end
end

---@param src integer
---@param id any
---@return boolean
local function owns(src, id)
    for _, character in ipairs(Core.list(src)) do
        if character.id == id then return true end
    end
    return false
end

lib.callback.register('{{name}}:list', oneAtATime(Core.list))

lib.callback.register('{{name}}:look', function(src, id)
    if not Guard.allow(src, 'look', 3, 20) or not Entry.isWaiting(src) or not owns(src, id) then return false end
    return Core.look(id)
end)

lib.callback.register('{{name}}:create', oneAtATime(function(src, input)
    local data, reason = Input.character(input)
    if not data then return false, reason end
    if #Core.list(src) >= Config.Slots then return false, 'no_slot' end
    return Core.create(src, data)
end))

lib.callback.register('{{name}}:play', oneAtATime(function(src, id)
    if not owns(src, id) then return false, 'refused' end
    return Core.play(src, id)
end))

lib.callback.register('{{name}}:delete', oneAtATime(function(src, id)
    if not Config.CanDelete or not owns(src, id) then return false, 'refused' end
    return Core.delete(src, id)
end))
