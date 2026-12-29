Config = Config or {}

Config.PhoneApp = {
    id = '{{ident}}', -- never change it later: the phones remember who installed the app by it
    name = '{{title}}',
    description = 'Small ads of the town', -- shown in the store of the phone
    icon = 'web/phone/icon.svg',
    installed = true, -- false: players get it from the store of the phone
    command = 'townapp', -- opens the app in a frame of its own, for a server without a phone; false: never
}
