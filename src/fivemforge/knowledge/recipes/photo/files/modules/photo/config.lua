Config = Config or {}

Config.Photo = {
    command = 'photo',
    range = 12.0, -- metres from the player
    speed = 3.0, -- metres a second, three times as fast with Shift
    -- Looks to switch through. The names of the values: fivemforge data timecycle-vars
    looks = {
        {}, -- as the game looks
        { postfx_desaturation = 0.0 }, -- black and white
        { postfx_desaturation = 1.35, postfx_exposure = 0.2 }, -- strong colours
        { postfx_correct_col_b = 0.82, postfx_correct_col_g = 0.95, postfx_vignetting_intensity = 0.4 }, -- warm
        { postfx_correct_col_r = 0.84, postfx_desaturation = 0.8 }, -- cold
        { postfx_desaturation = 0.65, postfx_noise = 0.25, postfx_vignetting_intensity = 0.6 }, -- old film
    },
}
