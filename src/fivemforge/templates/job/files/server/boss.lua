---The job data of a boss who stands at the desk, or nil. Every action asks again: a boss can be fired meanwhile.
---@param src integer
local function bossAtDesk(src)
    local job = EmployeeJob(src)
    return job and job.boss and Guard.near(src, Config.BossPoint, Config.Distance + 2.0) and job or nil
end

---Somebody the boss may manage: works here and stands below the boss.
---@param src integer
---@param charId any
---@return { id: string, name: string, grade: integer }?
local function subordinate(src, charId)
    local job = bossAtDesk(src)
    if not job or type(charId) ~= 'string' or charId == Framework.charId(src) then return nil end

    for _, person in ipairs(Framework.staff(Config.Job)) do
        if person.id == charId then return person.grade < job.grade and person or nil end
    end
end

---@param src integer
---@return { balance: integer, staff: table[], grades: table[], nearby: table[] }? menu
lib.callback.register('{{name}}:boss', function(src)
    local job = Guard.allow(src, 'boss', 2, 4) and bossAtDesk(src)
    if not job then return nil end

    local nearby = {}
    for _, player in ipairs(lib.getNearbyPlayers(Config.BossPoint, Config.HireDistance)) do
        if player.id ~= src and Framework.charId(player.id) and not EmployeeJob(player.id) then
            nearby[#nearby + 1] = { id = player.id, name = Framework.charName(player.id) }
        end
    end
    local staff = Framework.staff(Config.Job)
    for _, person in ipairs(staff) do person.below = person.grade < job.grade end
    return { balance = Account.balance(), staff = staff, grades = Framework.grades(Config.Job), nearby = nearby }
end)

---@param direction 'deposit'|'withdraw'
---@return string result a key in locales/
lib.callback.register('{{name}}:transfer', function(src, direction, amount)
    if not Guard.allow(src, 'transfer', 1, 3) then return 'slow_down' end

    amount = Guard.int(amount, 1, Config.MaxTransfer)
    if not amount or not bossAtDesk(src) then return 'refused' end

    if direction == 'deposit' then
        if not Framework.removeMoney(src, 'bank', amount, '{{name}} deposit') then return 'no_money' end
        if not Account.add(amount) then
            Framework.addMoney(src, 'bank', amount, '{{name}} refund')
            return 'refused'
        end
    elseif direction == 'withdraw' then
        if not Account.take(amount) then return 'account_empty' end
        if not Framework.addMoney(src, 'bank', amount, '{{name}} withdrawal') then
            Account.add(amount)
            return 'refused'
        end
    else
        return 'refused'
    end
    TriggerEvent('{{name}}:transferred', src, direction, amount)
    return 'transferred'
end)

---@return string result a key in locales/
lib.callback.register('{{name}}:setGrade', function(src, charId, grade)
    if not Guard.allow(src, 'staff', 1, 3) then return 'slow_down' end

    local job, person = bossAtDesk(src), subordinate(src, charId)
    if not job or not person then return 'refused' end
    for _, known in ipairs(Framework.grades(Config.Job)) do
        if known.grade == grade and grade < job.grade then
            return Framework.setJob(charId, Config.Job, grade) and 'grade_set' or 'refused'
        end
    end
    return 'refused'
end)

---@return string result a key in locales/
lib.callback.register('{{name}}:fire', function(src, charId)
    if not Guard.allow(src, 'staff', 1, 3) then return 'slow_down' end
    if not subordinate(src, charId) then return 'refused' end
    return Framework.setJob(charId, Config.Job) and 'fired' or 'refused'
end)

---@return string result a key in locales/
lib.callback.register('{{name}}:hire', function(src, target)
    if not Guard.allow(src, 'staff', 1, 3) then return 'slow_down' end

    target = Guard.int(target, 1, 65535)
    if not target or target == src or not bossAtDesk(src) or EmployeeJob(target) then return 'refused' end
    if not Guard.near(target, Config.BossPoint, Config.HireDistance) then return 'nobody_near' end
    if not Ask(target, 'hire_question', Framework.charName(src), Config.Label) then return 'declined' end

    local charId = Framework.charId(target)
    if not bossAtDesk(src) or not charId then return 'refused' end
    return Framework.setJob(charId, Config.Job, Framework.grades(Config.Job)[1].grade) and 'hired' or 'refused'
end)
