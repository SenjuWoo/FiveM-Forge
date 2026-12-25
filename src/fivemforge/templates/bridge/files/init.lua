-- For other resources: shared_script '@{{name}}/init.lua' gives them the global Bridge, a call away from this one.
local bridge = exports['{{name}}']

Bridge = setmetatable({}, {
    __index = function(self, name)
        local function call(...)
            return bridge[name](bridge, ...)
        end

        rawset(self, name, call)
        return call
    end,
})
