local T_CARS <const> = 'ember_cars'
local PREFIX = 'ember_garage_'
local Ember = exports.ember_core:GetCore()

local function create(name)
    MySQL.query.await(('CREATE TABLE IF NOT EXISTS `%s` (id INT PRIMARY KEY, plate VARCHAR(8))'):format(name))
end

create(T_CARS)
create(PREFIX .. 'spots')

exports('reset', function(plate, town)
    for _, name in ipairs({ T_CARS, PREFIX .. 'spots' }) do
        MySQL.update.await(('DELETE FROM %s WHERE plate = ?'):format(name), { plate })
    end
    MySQL.update('UPDATE ember_people SET money = money - ? WHERE id = ?', { Ember.Config.StartMoney, 1 })
    return MySQL.query.await('select * from ' .. PREFIX .. town)
end)

Market { listings = 'ember_offers', label = 'Offers' }
