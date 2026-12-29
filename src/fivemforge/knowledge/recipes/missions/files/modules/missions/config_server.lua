-- The missions. Only the server reads this file. Every text may also be a key from locales/.
--
--   title, text       what the giver says about it
--   needs             who may start it (modules/conditions)
--   every             seconds until the same character may do it again
--   seconds           time limit for all of it; left out: none
--   deposit           paid at the start and given back at the end (modules/reward: cash, bank, items)
--   reward            for everybody who took part
--   activity          what it counts as for skills and daily tasks; default 'mission'
--
-- Steps, one after the other. `text` is what the card on the screen says. `reward` may be in every step. Where a place stands,
-- a list of places may stand: one is chosen each time.
--   { go = vector3(...), radius = 8.0, drive = true }                      be there; drive: in the vehicle of the mission
--   { vehicle = 'mule', type = 'automobile', at = vector4(...) }           get in; it goes away at the end
--   { work = vector3(...), label = 'Load', seconds = 5, game = 'wires' }   press the key and work; also anim, scenario, prop
--   { hand = vector3(...), label = 'Hand in', price = { items = { ... } } }
--   { talk = vector4(...), model = 'a_m_m_farmer_01', label = 'Talk', says = 'Take this.' }
--   { clear = { vector4(...), vector4(...) }, model = 's_m_y_blackops_01', weapon = 'WEAPON_PISTOL', accuracy = 25 }
--   { hold = vector3(...), radius = 15.0, seconds = 60 }                   stay there
--   { escort = 'a_m_m_farmer_01', from = vector4(...), to = vector3(...), radius = 6.0 }
--   { ride = 'a_m_m_farmer_01', from = vector4(...), to = vector3(...) }   somebody who gets into the vehicle of the mission and out again
--   { waves = { vector4(...), vector4(...) }, sets = { 3, 5, 8 }, model = { 'g_m_y_lost_01', 'g_m_y_lost_02' }, weapon = 'WEAPON_BAT' }
--                                                                          groups of 3, 5 and 8 that attack; they come from these places
--     with boss = { model = 'g_m_m_chicold_01', weapon = 'WEAPON_PUMPSHOTGUN', health = 1500, calls = 3 } in it, one strong enemy
--                                                                          comes last and calls 3 more when half of his health is gone
-- To take a photograph is work with scenario = 'WORLD_HUMAN_PAPARAZZI'.
Config.MissionList = {
    scrap_run = {
        title = 'The lost load',
        text = 'A box fell off my truck near the old plane. Get it before somebody else does.',
        every = 1800,
        seconds = 900,
        reward = { cash = 400 },
        steps = {
            { go = vector3(2351.5, 3132.96, 48.2), radius = 25.0, text = 'Look around at the plane wreck' },
            { work = vector3(2351.5, 3132.96, 48.2), label = 'Search the scrap', seconds = 8, scenario = 'PROP_HUMAN_BUM_BIN', text = 'Search the scrap' },
            { talk = vector4(2403.51, 3127.95, 48.15, 270.0), label = 'Give Otis the box', says = 'That is the one. Here is your share.', text = 'Bring the box to Otis' },
        },
    },
}
