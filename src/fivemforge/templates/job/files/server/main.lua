---The job data of a player who works here, or nil.
---@param src integer
function EmployeeJob(src)
    local job = Framework.job(src)
    return job and job.name == Config.Job and job or nil
end

---Asks a player for consent and waits for the answer. One question at a time per player.
---@param target integer
---@param question string a key in locales/
---@param ... string|number
---@return boolean
function Ask(target, question, ...)
    local args = { ... }
    local _, yes = Guard.exclusive('ask:' .. target, function()
        return lib.callback.await('{{name}}:ask', target, question, table.unpack(args))
    end)
    return yes == true
end

---What the client needs to know about its own job: which points to show.
local function clientJob(job)
    return job and job.name == Config.Job and { duty = job.duty, boss = job.boss } or false
end

Framework.onJobChange(function(src, job)
    TriggerClientEvent('{{name}}:job', src, clientJob(job))
end)

lib.callback.register('{{name}}:job', function(src)
    return clientJob(Framework.job(src))
end)

RegisterNetEvent('{{name}}:duty', function()
    local src = source
    if not Guard.allow(src, 'duty', 0.5, 2) or not Guard.near(src, Config.DutyPoint, Config.Distance + 2.0) then return end

    local job = EmployeeJob(src)
    if job then Framework.setDuty(src, not job.duty) end
end)

---Bills a customer who stands next to the employee. The customer has to agree.
---@return string result a key in locales/
lib.callback.register('{{name}}:invoice', function(src, target, amount, reason)
    if not Guard.allow(src, 'invoice', 0.2, 2) then return 'slow_down' end

    local job = EmployeeJob(src)
    target, amount = Guard.int(target, 1, 65535), Guard.int(amount, 1, Config.MaxInvoice)
    if not job or not job.duty or not target or not amount or target == src then return 'refused' end
    if type(reason) ~= 'string' or #reason == 0 or #reason > 100 then return 'refused' end

    local function together()
        local ped = GetPlayerPed(src)
        return ped ~= 0 and Framework.charId(target) and Guard.near(target, GetEntityCoords(ped), Config.InvoiceDistance, GetPlayerRoutingBucket(src))
    end
    if not together() then return 'nobody_near' end
    if not Ask(target, 'invoice_question', Framework.charName(src), amount, reason) then return 'declined' end
    if not together() or not EmployeeJob(src) then return 'nobody_near' end -- the answer can take a while
    if not Framework.removeMoney(target, 'bank', amount, '{{name}} invoice') then return 'customer_no_money' end

    -- The company first: when its account cannot be written, the customer gets the money back and nobody was paid.
    local commission = amount * Config.Commission // 100
    local answered, booked = pcall(Account.add, amount - commission)
    if not answered or not booked then
        if not Framework.addMoney(target, 'bank', amount, '{{name}} refund') then
            print(('^1%d could not be booked and not be given back to player %d^7'):format(amount, target))
        end
        return 'refused'
    end
    if commission > 0 and not Framework.addMoney(src, 'bank', commission, '{{name}} commission') then
        Account.add(commission) -- the employee has left: the company keeps it
    end
    TriggerEvent('{{name}}:invoicePaid', src, target, amount, reason)
    return 'invoice_paid'
end)
