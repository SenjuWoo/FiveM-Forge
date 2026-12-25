Seen = {}
for _, name in ipairs({ 'serverEntityCreated', 'entityCreating', 'entityCreated' }) do
    AddEventHandler(name, function() Seen[#Seen + 1] = name end)
end
