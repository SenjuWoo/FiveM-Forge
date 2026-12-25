--[[
  Stand-ins for resources this PC does not have, such as pma-voice or a paid phone:
    Sim.new{ stubs = { ['pma-voice'] = { server = 'Lua text', client = 'Lua text' } } }
  They start before everything else. Put into one only what the source or the documentation of the real resource says.
]]
return function(w, opts)
  local names = {}
  for name in pairs(opts.stubs or {}) do names[#names + 1] = name end
  table.sort(names, function(a, b) return a > b end)
  w.files = w.files or {}
  for _, name in ipairs(names) do
    local def = { name = name, path = '', system = true, meta = {}, clientFiles = { [''] = true } }
    for _, side in ipairs({ 'server', 'client' }) do
      local file = ('%s/%s.lua'):format(name, side)
      w.files[file] = opts.stubs[name][side]
      def[side] = w.files[file] and { { path = file, chunk = '@' .. file } } or {}
    end
    if not w.defs[name] then table.insert(w.order, 1, name) end
    w.defs[name] = def
  end
end
