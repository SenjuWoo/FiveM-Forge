Config = {
    Group = 'miner',
    Office = vec3(2832.3, 2797.6, 57.5), -- join, go on and off duty, sell
    Rocks = {
        vec3(2938.0, 2772.4, 39.2),
        vec3(2951.6, 2768.7, 39.0),
        vec3(2976.4, 2793.2, 40.9),
        vec3(2948.0, 2817.8, 42.3),
    },
    Radius = 2.0,
    MineSeconds = 8,
    RestSeconds = 60, -- before the same player can mine the same rock again
    Load = 10, -- stones a player can carry
    Pay = { 40, 55 }, -- for each stone, by grade
}
