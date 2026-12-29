Config = Config or {}

Config.Pets = {
    command = 'pet',
    -- sit: the animation; left out: the animal just stands still
    kinds = {
        { id = 'shepherd', label = 'pet_dog', model = 'a_c_shepherd', price = 500, sit = { dict = 'creatures@rottweiler@amb@world_dog_sitting@base', clip = 'base' } },
        { id = 'husky', label = 'pet_husky', model = 'a_c_husky', price = 800, sit = { dict = 'creatures@rottweiler@amb@world_dog_sitting@base', clip = 'base' } },
        { id = 'pug', label = 'pet_pug', model = 'a_c_pug', price = 300 },
        { id = 'cat', label = 'pet_cat', model = 'a_c_cat_01', price = 200 },
    },
}
