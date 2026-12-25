-- qbx_core lists, makes, loads and deletes characters itself; the client asks it directly (client/core.lua).
Core = {}

---@return string? problem why this resource must not take charge
function Core.problem()
    local config = LoadResourceFile('qbx_core', 'config/client.lua') or ''
    if not config:find('useExternalCharacters%s*=%s*true') then
        return 'qbx_core shows a selection too. Set useExternalCharacters = true in qbx_core/config/client.lua.'
    end
end

---@param src integer
---@return { id: string, gender: 'male'|'female', job: string, position: vector4? }?
function Core.character(src)
    local player = exports.qbx_core:GetPlayer(src)
    if not player then return nil end

    local data = player.PlayerData
    local at = data.position
    return {
        id = data.citizenid,
        gender = data.charinfo.gender == 1 and 'female' or 'male',
        job = data.job.name,
        position = at and vec4(at.x, at.y, at.z, at.w or 0.0),
    }
end

---@param src integer
---@param bucket integer
function Core.setBucket(src, bucket) exports.qbx_core:SetPlayerBucket(src, bucket) end

---@param character table
---@return boolean undressed true when the editor has to open
function Core.isUndressed(character)
    return GetResourceState('illenium-appearance') == 'started'
        and not MySQL.scalar.await('SELECT 1 FROM playerskins WHERE citizenid = ? AND active = 1', { character.id })
end

---@param src integer
function Core.logout(src) exports.qbx_core:Logout(src) end
