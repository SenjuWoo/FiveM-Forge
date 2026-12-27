-- Keeps where the player stopped each episode and the last one played on their PC, and hands the page the shows.
local SAVE, LAST = 'episode', 'last'

local config = { shows = {}, last = nil } ---@type table what the page gets once: shows, episodes and saved places
local byId = {} ---@type table<string, table<string, table>> show id -> episode id -> the episode the page got

---@param showId string
---@param episodeId string
---@return table?
local function find(showId, episodeId)
    local show = byId[showId]
    return show and show[episodeId] or nil
end

---@param showId string
---@param episodeId string
---@return { position: number, speed: number, duration: number }?
local function read(showId, episodeId)
    local text = GetResourceKvpString(('episode:%s:%s'):format(showId, episodeId))
    if not text then return end

    local ok, saved = pcall(json.decode, text)
    if ok and type(saved) == 'table' and type(saved.position) == 'number' and saved.position >= 0 and saved.position < math.huge then
        local speed = type(saved.speed) == 'number' and math.min(2.0, math.max(0.5, saved.speed)) or 1.0
        local duration = type(saved.duration) == 'number' and saved.duration > 0 and saved.duration < math.huge and saved.duration or 0.0
        return { position = saved.position, speed = speed, duration = duration }
    end
end

---@param episode table
---@return string
local function urlOf(episode)
    return episode.file:match('^https?://') and episode.file or ('audio/' .. episode.file)
end

for _, show in ipairs(Config.Shows) do
    local episodes = {}
    byId[show.id] = {}
    for _, episode in ipairs(show.episodes) do
        local entry = { id = episode.id, title = episode.title, url = urlOf(episode), saved = read(show.id, episode.id) }
        byId[show.id][episode.id] = entry
        episodes[#episodes + 1] = entry
    end
    config.shows[#config.shows + 1] = { id = show.id, title = show.title, author = show.author, episodes = episodes }
end

local last = json.decode(GetResourceKvpString(LAST) or 'null')
if type(last) == 'table' and find(last.show, last.episode) then config.last = { show = last.show, episode = last.episode } end

Page.config = config

RegisterNUICallback('save', function(data, cb)
    cb({})
    if type(data) ~= 'table' then return end

    local entry = find(data.show, data.episode)
    local position = tonumber(data.position)
    if not entry or not position or position ~= position or position < 0 or position == math.huge then return end

    local speed = math.min(2.0, math.max(0.5, tonumber(data.speed) or 1.0))
    local duration = tonumber(data.duration) or 0.0
    local saved = { position = position, speed = speed, duration = duration > 0 and duration < math.huge and duration or 0.0 }
    entry.saved = saved
    config.last = { show = data.show, episode = data.episode }
    SetResourceKvp(('episode:%s:%s'):format(data.show, data.episode), json.encode(saved))
    SetResourceKvp(LAST, json.encode(config.last))
end)

RegisterCommand('{{ident}}', function()
    if Page.open then return Page.hide() end
    Page.show({})
end, false)
TriggerEvent('chat:addSuggestion', '/{{ident}}', locale('help'))

---@param show string?
---@param episode string?
---@return boolean shown
exports('open', function(show, episode)
    if show ~= nil and not (episode ~= nil and find(show, episode)) then return false end
    return Page.show(show and { play = { show = show, episode = episode } } or {})
end)

exports('close', function() Page.hide() end)

AddEventHandler('onResourceStop', function(name)
    if name == GetCurrentResourceName() and Page.open then Page.hide() end
end)
