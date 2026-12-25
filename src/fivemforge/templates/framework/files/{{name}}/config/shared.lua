Config = {
    Slots = 4, -- characters per player
    NameLength = { min = 2, max = 20 },
    BirthYears = { min = 1930, max = 2008 },
    Models = { male = `mp_m_freemode_01`, female = `mp_f_freemode_01` },

    -- Where the character stands while the player chooses, and the camera in front of it.
    Selection = {
        ped = vec4(969.25, 72.61, 116.18, 276.55),
        camera = vec4(972.2, 72.9, 116.68, 97.27),
    },

    -- After this many seconds a dead player wakes up at the nearest hospital. Set it to false when another resource
    -- (an ambulance job) takes care of the dead.
    RespawnSeconds = 30,
    Hospitals = {
        vec4(340.5, -1396.8, 32.5, 50.0),
        vec4(1839.4, 3672.7, 34.3, 210.0),
        vec4(-247.8, 6331.5, 32.4, 225.0),
    },

    StarveDamage = 10, -- health lost each minute while a status is at zero
}
