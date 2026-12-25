-- shared_script '@ember_core/shared/import.lua'
Ember = exports.ember_core:GetCore()

local proxy = {
    __index = function(person, method)
        return function(...) return exports.ember_core:CallPerson(person.source, method, ...) end
    end,
}

function Ember.GetPlayer(source)
    local data = exports.ember_core:GetPlayer(source)
    return data and setmetatable(data, proxy)
end
