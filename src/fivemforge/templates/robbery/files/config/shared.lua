-- Read by the server and by every client: nothing secret in here.
Config = {}

Config.Distance = 1.5 -- metres from which a register can be used
Config.SkillCheck = { 'easy', 'easy', 'medium' } -- before a robbery starts; false turns it off

---@class Place
---@field label string
---@field coords vector3
---@field seconds integer how long the robbery takes

---@type table<string, Place>
Config.Places = {
    innocence = { label = '24/7 Innocence Blvd', coords = vector3(24.47, -1344.99, 29.49), seconds = 45 },
    ginger = { label = 'LTD Little Seoul', coords = vector3(-706.08, -915.42, 19.21), seconds = 45 },
    grove = { label = 'LTD Grove Street', coords = vector3(-47.24, -1757.65, 29.53), seconds = 45 },
    mirror = { label = 'LTD Mirror Park', coords = vector3(1165.05, -324.49, 69.2), seconds = 45 },
    sandy = { label = '24/7 Sandy Shores', coords = vector3(1960.13, 3740.0, 32.34), seconds = 60 },
}
