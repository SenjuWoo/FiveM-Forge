-- A card with the rules. Whoever accepted this version is not asked again.

---@param problem string? shown when the box was left empty
---@return table
local function card(problem)
    local body = { { type = 'TextBlock', size = 'Large', weight = 'Bolder', text = Config.Rules.Title, wrap = true } }
    for i, line in ipairs(Config.Rules.Lines) do
        body[#body + 1] = { type = 'TextBlock', text = ('%d. %s'):format(i, line), wrap = true, spacing = 'Small' }
    end
    body[#body + 1] = { type = 'Input.Toggle', id = 'accepted', title = locale('rules_accept'), value = 'false', valueOn = 'true', valueOff = 'false' }
    if problem then body[#body + 1] = { type = 'TextBlock', text = problem, color = 'Attention', wrap = true } end

    return {
        type = 'AdaptiveCard',
        ['$schema'] = 'http://adaptivecards.io/schemas/adaptive-card.json',
        version = '1.0',
        body = body,
        actions = { { type = 'Action.Submit', title = locale('rules_continue') } },
    }
end

Gate.add('rules', function(player, ui)
    if not player.account then return nil end -- staff without a database
    local seen = MySQL.scalar.await('SELECT rules_version FROM {{ident}}_accounts WHERE id = ?', { player.account })
    if seen >= Config.Rules.Version then return nil end

    local problem
    for _ = 1, 3 do
        local data = ui.ask(card(problem))
        if not data then return locale('rules_time') end
        if data.accepted == 'true' then
            MySQL.update.await('UPDATE {{ident}}_accounts SET rules_version = ? WHERE id = ?', { Config.Rules.Version, player.account })
            return nil
        end
        problem = locale('rules_missing')
    end
    return locale('rules_refused')
end)
