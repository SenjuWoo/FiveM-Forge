-- Who has no licence or no readable name gets no further. Nothing here needs the database.

-- Letters nobody sees, which make two names look the same or a name look empty.
local INVISIBLE <const> = { { 0x00AD, 0x00AD }, { 0x115F, 0x1160 }, { 0x200B, 0x200F }, { 0x202A, 0x202E }, { 0x2060, 0x206F }, { 0x3164, 0x3164 }, { 0xFEFF, 0xFEFF } }

---@param name string
---@param staff boolean
---@return string? problem key of the text
local function problem(name, staff)
    local length = utf8.len(name)
    if not length or name:find('[%c<>]') or name:find('%^%d') then return 'name_letters' end -- <b> and ^1 change how other pages and the chat look
    for _, code in utf8.codes(name) do
        for _, range in ipairs(INVISIBLE) do
            if code >= range[1] and code <= range[2] then return 'name_letters' end
        end
    end
    if length < Config.Name.Min or length > Config.Name.Max or not name:find('%S') then return 'name_length' end

    local lower = name:lower()
    for _, word in ipairs(not staff and Config.Name.Blocked or {}) do
        if lower:find(word, 1, true) then return 'name_blocked' end
    end
end

Gate.add('identifiers', function(player)
    if not player.ids.license2 and not player.ids.license then return locale('no_licence') end
    for _, kind in ipairs(Config.Require) do
        if not player.ids[kind] then return Gate.withContact(locale('need_' .. kind)) end
    end
end)

Gate.add('name', function(player)
    local text = problem(player.name, player.staff)
    if text then return locale(text, Config.Name.Min, Config.Name.Max) end
end)
