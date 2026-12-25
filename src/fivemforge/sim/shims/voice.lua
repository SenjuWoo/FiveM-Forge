--[[
  The voice channels of FiveM for GTAV Enhanced: which exist, who sits in them, who would hear whom. There is no sound, only the
  rules of docs.fivem.net/docs/scripting-manual/voice. Sim.new{ convars = { gamename = 'gta5enhanced' } } makes the natives exist.
    p:hears(other)        true when the voice of other reaches p now
    sim:voiceChannels()   { { id, mode, distance, members = { [src] = { muted, deaf } } } }
]]
local World, api = ...
local Sim, Player = api.Sim, api.Player
local FULL <const> = 65535
local FLAT <const>, SPATIAL <const>, TEMPORARY <const> = 0, 1, 3

local function leave(w, id, src)
  local channel = w.voice.channels[id]
  if not channel then return end
  channel.members[src] = nil
  if channel.mode == TEMPORARY and not next(channel.members) then w.voice.channels[id] = nil end
end

local drop = World.drop
function World:drop(client, ...)
  drop(self, client, ...)
  for id in pairs(self.voice.channels) do leave(self, id, client.id) end
  self.voice.range[client.id] = nil
end

function Sim:voiceChannels()
  local list = {}
  for id, c in pairs(self.world.voice.channels) do list[#list + 1] = { id = id, mode = c.mode, distance = c.distance, members = c.members } end
  table.sort(list, function(a, b) return a.id < b.id end)
  return list
end

function Player:hears(other)
  local w = self.sim.world
  if w.convars.gamename ~= 'gta5enhanced' then error("p:hears needs Sim.new{ convars = { gamename = 'gta5enhanced' } }", 2) end
  for _, c in pairs(w.voice.channels) do
    local me, them = c.members[self.id], c.members[other.id]
    if me and them and not me.deaf and not them.muted then
      if c.mode == FLAT then return true end
      local range = w.voice.range[other.id] or 0.0
      local reach = range > 0.0 and math.min(range, c.distance) or c.distance
      if c.mode ~= 2 and #(self.realm.ped.pos - other.realm.ped.pos) <= reach then return true end
    end
  end
  return false
end

return function(w)
  w.voice = { channels = {}, range = {}, next = 0 }
  local voice, native = w.voice, w.mocks.server

  -- The channel and the number of the player, or nothing with a warning: a wrong id does nothing in the game either.
  local function member(name, id, src)
    src = tonumber(src)
    local channel = voice.channels[id]
    if not channel then w:note('warnings', { where = 'voice', message = ('%s: there is no channel %s'):format(name, tostring(id)) }) end
    return channel and w.clients[src] and channel, src
  end

  function native.CreateVoiceChannel(mode, distance)
    if mode == FLAT and distance ~= 0 then error('max distance must be 0 for non-spatial channels', 0) end
    local id = voice.next
    if id >= FULL then return FULL end
    voice.next = id + 1
    voice.channels[id] = { mode = mode, distance = distance, members = {} }
    return id
  end
  function native.DeleteVoiceChannel(id) voice.channels[id] = nil end
  function native.AddPlayerToVoiceChannel(id, src)
    local channel, player = member('AddPlayerToVoiceChannel', id, src)
    if channel then channel.members[player] = { muted = false, deaf = false } end -- joining again clears both
  end
  function native.RemovePlayerFromVoiceChannel(id, src) leave(w, id, tonumber(src)) end
  function native.SetPlayerMutedInVoiceChannel(id, src, muted)
    local channel, player = member('SetPlayerMutedInVoiceChannel', id, src)
    if channel and channel.members[player] then channel.members[player].muted = muted == true or muted == 1 end
  end
  function native.SetPlayerDeafInVoiceChannel(id, src, deaf)
    local channel, player = member('SetPlayerDeafInVoiceChannel', id, src)
    if channel and channel.members[player] then channel.members[player].deaf = deaf == true or deaf == 1 end
  end
  function native.SetPlayerVoiceProximityRange(src, metres)
    if metres < 0.0 or metres > 512.0 then error('the range must be from 0.0 to 512.0', 0) end
    src = tonumber(src)
    if not w.clients[src] then return false end
    voice.range[src] = metres
    return true
  end

  local muted = {}
  function native.MumbleSetPlayerMuted(src, on) muted[tonumber(src)] = on == true or on == 1 end
  function native.MumbleIsPlayerMuted(src) return muted[tonumber(src)] == true end
end
