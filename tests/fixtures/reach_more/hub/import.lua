Hub = exports.hub:core()
if IsDuplicityVersion() then
    function Hub.net(name, opts, fn)
        RegisterNetEvent(name, function(...)
            local src = source
            if opts.role and not Hub.hasRole(src, opts.role) then return end
            fn(src, ...)
        end)
    end
end
