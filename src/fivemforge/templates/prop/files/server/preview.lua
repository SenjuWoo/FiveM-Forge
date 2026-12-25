local MODEL <const> = '{{model}}'

-- /{{ident}} [model]: puts the prop in front of you, again to remove it.
-- Restricted: allow it with  add_ace group.admin command.{{ident}} allow
RegisterCommand('{{ident}}', function(source, args)
    if source == 0 then
        print('This command needs a player: the prop appears in front of them.')
        return
    end
    TriggerClientEvent('{{name}}:preview', source, args[1] or MODEL)
end, true)
