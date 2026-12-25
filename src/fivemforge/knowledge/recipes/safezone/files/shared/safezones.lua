-- Areas without fights: a centre and a radius in metres.
SafeZones = {
    list = {
        { name = 'Pillbox Hospital', coords = vector3(298.6, -584.5, 43.3), radius = 60.0 },
        { name = 'Legion Square', coords = vector3(195.2, -933.8, 30.7), radius = 70.0 },
    },
}

---@param coords vector3
---@return { name: string, coords: vector3, radius: number }?
function SafeZones.at(coords)
    for _, zone in ipairs(SafeZones.list) do
        if #(coords - zone.coords) <= zone.radius then return zone end
    end
end
