-- Only the server reads this file.
Config.SpeedCamera.command = 'speedcam' -- /speedcam 80 puts one up where you stand, /speedcam 0 takes the nearest away
Config.SpeedCamera.staff = 'group.admin' -- who may do that: an ace or group of server.cfg
Config.SpeedCamera.radius = 22.0 -- metres around a camera that it sees
Config.SpeedCamera.fines = { { over = 8, price = 80 }, { over = 25, price = 250 }, { over = 60, price = 900 } } -- so much over the limit, or more
Config.SpeedCamera.free = { 'police', 'sheriff', 'ambulance' } -- on duty in these jobs nobody pays
Config.SpeedCamera.rest = 20 -- seconds until the same camera takes the same driver again
