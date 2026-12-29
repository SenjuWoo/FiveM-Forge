--[[
  Things that happen on a server and that a spec would have to spell out field by field: a hit, an explosion, the restart txAdmin announces.
  The events and their fields stand in knowledge/data/events.json.
]]
local World, api = ...
local Player, Sim = api.Player, api.Sim
local function hash(name) local h = type(name) == 'number' and name or joaat(name) h = h & 0xFFFFFFFF return h >= 0x80000000 and h - 0x100000000 or h end

-- This player hits another one, or any entity: the server may refuse it with CancelEvent(). Returns whether it counted.
function Player:damage(target, weapon, amount)
  local w = self.sim.world
  local e = target.realm and target.realm.ped or target
  amount = amount or 20
  local kills = e.health - amount < 100 and e.type == 'ped' or e.health - amount <= 0
  w:emit(w.server, 'weaponDamageEvent', '', tostring(self.id), {
    weaponType = hash(weapon or 'WEAPON_PISTOL') & 0xFFFFFFFF, weaponDamage = amount, overrideDefaultDamage = true, hitGlobalId = e.net, hitGlobalIds = { e.net },
    hitComponent = 0, willKill = kills, silenced = false, damageFlags = 0,
  })
  if w.lastCancelled or e.invincible then return false end
  e.health = kills and 0 or e.health - amount
  if kills then e.killer, e.killedWith = self.realm.ped, hash(weapon or 'WEAPON_PISTOL') end
  for _, c in pairs(w.clients) do
    if not c.gone and c.ped and (c.ped == e or c == self.realm or w:knows(c, 'entity:' .. e.net)) then
      w:emit(c, 'gameEventTriggered', '', 'CEventNetworkEntityDamage',
        { w:handle(c, e), w:handle(c, self.realm.ped), 0, 0, 0, kills and 1 or 0, hash(weapon or 'WEAPON_PISTOL'), 0, 0, 0, 0, 0, 0 })
    end
  end
  self.sim:advance(w.latency)
  return true
end

-- An explosion this player's game reports. Returns false when the server cancelled it; it hurts nobody here.
function Player:explode(pos, kind)
  local w = self.sim.world
  pos = pos or self.realm.ped.pos
  w:emit(w.server, 'explosionEvent', '', tostring(self.id), {
    explosionType = kind or 2, posX = pos.x, posY = pos.y, posZ = pos.z, damageScale = 1.0, isAudible = true, isInvisible = false, cameraShake = 1.0, ownerNetId = self.realm.ped.net,
  })
  local counted = not w.lastCancelled
  self.sim:advance(w.latency)
  return counted
end

-- What txAdmin says before a planned restart, and with 0 seconds that the server goes down now.
function Sim:scheduledRestart(seconds)
  local w = self.world
  if seconds > 0 then
    w:emit(w.server, 'txAdmin:events:scheduledRestart', '', { secondsRemaining = seconds, translatedMessage = ('This server is scheduled to restart in %d seconds'):format(seconds) })
  else
    w:emit(w.server, 'txAdmin:events:serverShuttingDown', '', { delay = 5000, author = 'txAdmin', message = 'Server restarting' })
  end
  return self:advance(w.serverTick)
end
