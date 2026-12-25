if GetResourceState('es_extended') ~= 'started' then return end
MySQL.query('SELECT skin FROM users')
