-- Only the server reads this file.
Config.Race.fee = 100 -- every driver pays it, 0: free
Config.Race.fewest = 2 -- drivers; with fewer the money goes back
Config.Race.most = 12
Config.Race.wait = 30 -- seconds to join
Config.Race.shares = { 60, 30, 10 } -- percent of the pot for the first ones; what nobody wins goes to the winner
Config.Race.minutes = 10 -- then the race is over for everybody
Config.Race.needs = {} -- who may drive (modules/conditions)
Config.Race.draws = 'group.admin' -- who may use /drawtrack: an ace or group of server.cfg
