Config = Config or {}

Config.Farming = {
    can = 'watering_can', -- the item for watering, or false
    seconds = 4, -- for planting, watering and harvesting
    radius = 1.6,
    blip = { sprite = 469, colour = 2 },
    -- Seeds: the item, the name (a text or a key from locales/), and the plant everybody sees.
    plants = {
        cabbage_seed = { label = 'farming_cabbage', prop = 'prop_veg_crop_03_cab' },
        pumpkin_seed = { label = 'farming_pumpkin', prop = 'prop_veg_crop_03_pump' },
    },
    beds = {
        vector3(2030.0, 4900.0, 41.9),
        vector3(2034.0, 4904.0, 41.9),
        vector3(2038.0, 4908.0, 41.9),
        vector3(2026.0, 4904.0, 41.9),
        vector3(2030.0, 4908.0, 41.9),
        vector3(2034.0, 4912.0, 41.9),
    },
}
