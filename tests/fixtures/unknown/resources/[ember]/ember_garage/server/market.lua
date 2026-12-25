function Market(options)
    MySQL.query(('SELECT * FROM `%s` WHERE label = ?'):format(options.listings), { options.label })
end
