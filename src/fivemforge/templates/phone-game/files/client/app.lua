-- What this app does when it is opened and closed. In which phone it runs is the business of client/phone.lua.
App.onOpen(function() return {} end)
App.onClose(function() Page.game(false) end)
