-- Only the server reads this file.
Config.Hunting.most = 5 -- animals in one area at a time
Config.Hunting.every = 20 -- seconds until another one comes, while somebody is there
Config.Hunting.needs = {} -- who may skin, for example { skill = { hunting = 2 } }

-- chance: bigger numbers come more often
Config.Hunting.animals = {
    { chance = 50, model = 'a_c_deer', reward = { items = { raw_meat = { 2, 4 }, animal_hide = 1 } } },
    { chance = 30, model = 'a_c_boar', reward = { items = { raw_meat = { 1, 3 }, animal_hide = 1 } } },
    { chance = 20, model = 'a_c_rabbit_01', reward = { items = { raw_meat = 1 } } },
}
