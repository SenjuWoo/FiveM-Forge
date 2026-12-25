-- Read by the server and by every client: nothing secret in here.
Config = {}

Config.Job = '{{job}}' -- the job must exist in your framework
Config.Label = '{{title}}'

Config.Blip = { coords = vector3(-339.04, -135.53, 39.0), sprite = 446, colour = 5, scale = 0.8 }
Config.DutyPoint = vector3(-323.3, -128.79, 39.02)
Config.BossPoint = vector3(-319.19, -131.9, 37.98)
Config.Distance = 2.0 -- metres from which both points can be used
