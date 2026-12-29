Config = Config or {}

Config.Drone = {
    command = 'drone', -- or false
    item = 'camera_drone', -- false: everybody may fly
    model = 'ch_prop_casino_drone_02a',
    speed = 12.0, -- metres a second
    range = 250.0, -- metres from the pilot
    battery = 240, -- seconds
    views = true, -- night and heat view
}
