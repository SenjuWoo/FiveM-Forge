-- All SQL, except for money and vehicles: theirs stands next to the rules that depend on it.
Db = {}

---The account of a player, made on the first visit. Identifiers it did not have yet are added. One that belongs to
---another account stays there: moving it is a decision of the staff, see /linkuser.
---@param identifiers string[] the best first
---@return integer userId
function Db.user(identifiers)
    local owners, userId = {}, nil
    for _, row in ipairs(MySQL.query.await('SELECT identifier, user_id AS userId FROM {{ident}}_identifiers WHERE identifier IN (?)', { identifiers })) do
        owners[row.identifier] = row.userId
    end
    for _, identifier in ipairs(identifiers) do userId = userId or owners[identifier] end
    userId = userId or MySQL.insert.await('INSERT INTO {{ident}}_users (active_character_id) VALUES (NULL)')

    for _, identifier in ipairs(identifiers) do
        if not owners[identifier] then
            MySQL.insert.await('INSERT IGNORE INTO {{ident}}_identifiers (identifier, user_id) VALUES (?, ?)', { identifier, userId })
        end
    end
    return userId
end

---@param identifier string
---@return integer? userId
function Db.userOf(identifier)
    return MySQL.scalar.await('SELECT user_id FROM {{ident}}_identifiers WHERE identifier = ?', { identifier })
end

---@param from integer keeps nothing
---@param to integer gets its characters and identifiers
---@return boolean
function Db.mergeUsers(from, to)
    return MySQL.transaction.await({
        { query = 'UPDATE {{ident}}_characters SET user_id = ? WHERE user_id = ?', values = { to, from } },
        { query = 'UPDATE {{ident}}_identifiers SET user_id = ? WHERE user_id = ?', values = { to, from } },
    })
end

---Remembers who a player is, for the time after a restart of this resource.
---@param userId integer
---@param charId integer 0 = nobody
function Db.setActiveCharacter(userId, charId)
    MySQL.update('UPDATE {{ident}}_users SET active_character_id = NULLIF(?, 0) WHERE id = ?', { charId, userId })
end

---@param userId integer
---@return string? publicId
function Db.activeCharacter(userId)
    return MySQL.scalar.await('SELECT c.public_id FROM {{ident}}_users u JOIN {{ident}}_characters c ON c.id = u.active_character_id WHERE u.id = ?', { userId })
end

function Db.characters(userId)
    return MySQL.query.await([[
        SELECT public_id AS id, first_name AS firstName, last_name AS lastName, gender,
            DATE_FORMAT(birth_date, '%Y-%m-%d') AS birthDate, UNIX_TIMESTAMP(last_played) AS lastPlayed
        FROM {{ident}}_characters WHERE user_id = ? AND deleted_at IS NULL ORDER BY id
    ]], { userId })
end

---The user id is part of every query a client can cause: nobody loads or deletes the character of somebody else.
---@return integer? charId
function Db.characterId(publicId, userId)
    return MySQL.scalar.await('SELECT id FROM {{ident}}_characters WHERE public_id = ? AND user_id = ? AND deleted_at IS NULL', { publicId, userId })
end

function Db.character(charId)
    return MySQL.single.await([[
        SELECT id, public_id AS publicId, user_id AS userId, first_name AS firstName, last_name AS lastName, gender,
            DATE_FORMAT(birth_date, '%Y-%m-%d') AS birthDate, x, y, z, heading, statuses, metadata
        FROM {{ident}}_characters WHERE id = ?
    ]], { charId })
end

---A character with its accounts, or nothing at all.
---@return boolean
function Db.createCharacter(userId, publicId, data)
    return MySQL.startTransaction(function(query)
        local charId = query('INSERT INTO {{ident}}_characters (user_id, public_id, first_name, last_name, birth_date, gender) VALUES (?, ?, ?, ?, ?, ?)',
            { userId, publicId, data.firstName, data.lastName, data.birthDate, data.gender }).insertId
        for kind, amount in pairs(Config.StartMoney) do
            local id = query('INSERT INTO {{ident}}_accounts (character_id, kind, balance) VALUES (?, ?, ?)', { charId, kind, amount }).insertId
            if amount > 0 then
                query("INSERT INTO {{ident}}_ledger (to_id, amount, reason, resource) VALUES (?, ?, 'start money', '{{name}}')", { id, amount })
            end
        end
        return true
    end)
end

function Db.deleteCharacter(publicId, userId)
    return MySQL.update.await('UPDATE {{ident}}_characters SET deleted_at = NOW() WHERE public_id = ? AND user_id = ? AND deleted_at IS NULL', { publicId, userId }) == 1
end

local SAVE = 'UPDATE {{ident}}_characters SET x = ?, y = ?, z = ?, heading = ?, statuses = ?, metadata = ?, last_played = NOW() WHERE id = ?'

local function rows(characters)
    local list = {}
    for i, character in ipairs(characters) do
        local at = character.position
        list[i] = { at.x, at.y, at.z, at.w, json.encode(character.statuses), json.encode(character.metadata), character.id }
    end
    return list
end

---@param characters table[] one or more
function Db.saveCharacters(characters) MySQL.prepare.await(SAVE, rows(characters)) end

---The same without waiting for the answer, for the moment this resource stops.
---@param characters table[] one or more
function Db.saveCharactersNow(characters) MySQL.prepare(SAVE, rows(characters)) end

function Db.groups(charId)
    return MySQL.query.await('SELECT group_name AS name, grade, is_active AS active FROM {{ident}}_character_groups WHERE character_id = ?', { charId })
end

---Everybody in a group, also who is away: the highest grade first.
---@param name string
---@return { charId: integer, name: string, grade: integer }[]
function Db.members(name)
    return MySQL.query.await([[
        SELECT c.id AS charId, CONCAT(c.first_name, ' ', c.last_name) AS name, g.grade
        FROM {{ident}}_character_groups g JOIN {{ident}}_characters c ON c.id = g.character_id
        WHERE g.group_name = ? AND c.deleted_at IS NULL ORDER BY g.grade DESC, c.id
    ]], { name })
end

function Db.setGroup(charId, name, grade)
    if grade == 0 then
        MySQL.update.await('DELETE FROM {{ident}}_character_groups WHERE character_id = ? AND group_name = ?', { charId, name })
    else
        MySQL.update.await('INSERT INTO {{ident}}_character_groups (character_id, group_name, grade) VALUES (?, ?, ?) ON DUPLICATE KEY UPDATE grade = VALUES(grade)', { charId, name, grade })
    end
end

function Db.setGroupActive(charId, name, active)
    MySQL.update.await('UPDATE {{ident}}_character_groups SET is_active = ? WHERE character_id = ? AND group_name = ?', { active and 1 or 0, charId, name })
end
