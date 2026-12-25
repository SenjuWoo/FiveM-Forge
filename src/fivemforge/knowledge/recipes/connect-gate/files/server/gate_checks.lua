-- They run in this order: cheap ones first, cards last. Add your own with Gate.add from any later file.
local RESOURCE <const> = GetCurrentResourceName()
local PASSWORD <const> = GetConvar(RESOURCE .. ':password', '')

Gate.add('licence', function(player)
    if not player.licence then return 'Your game sent no Rockstar licence. Restart FiveM and try again.' end
end)

if GetConvarInt(RESOURCE .. ':allowlist', 0) == 1 then
    Gate.add('allowlist', function(player)
        if IsPlayerAceAllowed(player.src, RESOURCE .. '.join') then return nil end
        return ('This server lets in invited players only. Send this to the staff: %s'):format(player.licence)
    end)
end

if PASSWORD ~= '' then
    ---@param text string
    ---@return table
    local function card(text)
        return {
            type = 'AdaptiveCard',
            ['$schema'] = 'http://adaptivecards.io/schemas/adaptive-card.json',
            version = '1.0',
            body = {
                { type = 'TextBlock', size = 'Large', weight = 'Bolder', text = 'Password' },
                { type = 'TextBlock', text = text, wrap = true },
                { type = 'Input.Text', id = 'password', placeholder = 'Password', style = 'password', maxLength = 64 },
            },
            actions = { { type = 'Action.Submit', title = 'Continue' } },
        }
    end

    Gate.add('password', function(_, ui)
        local text = 'This server needs a password.'
        for _ = 1, 3 do
            local data = ui.ask(card(text))
            if not data then return 'No password was entered in time.' end
            if data.password == PASSWORD then return nil end
            text = 'That was not it. Try again.'
        end
        return 'Wrong password.'
    end)
end
