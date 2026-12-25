local cfg = HomesConfig
local Homes = {}

function Homes.bucket(id) return cfg.BucketBase + id end

RegisterNetEvent('ember_homes:enter', function(id, viewing)
    local source = source
    local person = Ember.GetPlayer(source)
    if not person or type(id) ~= 'number' then return end
    local bucket = viewing == true and cfg.ViewingBase + source or Homes.bucket(id)
    SetPlayerRoutingBucket(source, bucket)
end)

RegisterNetEvent('ember_homes:leave', function() SetPlayerRoutingBucket(source, 0) end)
