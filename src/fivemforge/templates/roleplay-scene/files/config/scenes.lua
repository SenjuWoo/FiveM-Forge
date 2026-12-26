-- roles: the first one is played by whoever starts the scene. at = metres to the right, in front and up, and degrees, seen from
--   the first role. ped = the NPC that takes the role when no player does; a role without it needs a player.
-- steps, in the order of their second `at`; one step can do several things at once:
--   who = role, dict, clip, flag (1 repeats, 2 stays in the last pose, 0 once; +48 upper body only), prop = { model, bone, offset?, rotation? }
--   sound = name in the resource with the sounds, heard from `who`; with `seconds` it is a loop that ends after them
--   say = key of locales/*.json, shown to everybody near for `seconds` (3)
--   camera = { pos = vector3, look = role or vector3, to = vector3?, fov = number? } for the players in the scene, for `seconds`
-- Seconds of a clip at which something happens: fivemforge anim timing dictionary:clip. Own clips: fivemforge anim make.
Config.Scenes = {
    cuffing = {
        seconds = 13.0,
        roles = {
            { id = 'officer' },
            { id = 'suspect', at = vector4(0.0, 1.131, 0.0, -45.0), ped = `a_m_y_hipster_01` },
        },
        steps = {
            { at = 0.0, who = 'officer', dict = 'mp_arrest_paired', clip = 'cop_p2_back_right', flag = 0, say = 'cuffing_hands' },
            { at = 0.0, who = 'suspect', dict = 'mp_arrest_paired', clip = 'crook_p2_back_right', flag = 0 },
            { at = 0.0, camera = { pos = vector3(2.2, -0.6, 0.6), look = 'suspect', to = vector3(1.6, 0.2, 0.4), fov = 45.0 }, seconds = 5.5 },
            { at = 2.0, who = 'suspect', sound = 'handcuffs' },
            { at = 3.0, who = 'suspect', sound = 'handcuffs' },
            { at = 5.6, who = 'suspect', dict = 'mp_arresting', clip = 'idle', flag = 49 },
            { at = 6.2, who = 'officer', dict = 'random@arrests', clip = 'generic_radio_chatter', flag = 48 },
            { at = 6.6, who = 'officer', sound = 'radio_click', say = 'cuffing_radio' },
            { at = 10.6, who = 'officer', sound = 'radio_click' },
        },
    },
    cpr = {
        seconds = 21.0,
        roles = {
            { id = 'medic' },
            { id = 'patient', at = vector4(-0.265, 0.888, 0.0, 56.6), ped = `a_f_y_hipster_02` },
        },
        steps = {
            { at = 0.0, who = 'medic', dict = 'mini@cpr@char_a@cpr_str', clip = 'cpr_pumpchest', flag = 1, say = 'cpr_stay' },
            { at = 0.0, who = 'patient', dict = 'mini@cpr@char_b@cpr_str', clip = 'cpr_pumpchest', flag = 1 },
            { at = 0.0, camera = { pos = vector3(-1.8, -0.4, 0.8), look = 'patient', to = vector3(-1.4, 0.6, 0.5), fov = 50.0 }, seconds = 7.0 },
            { at = 7.0, who = 'medic', dict = 'mini@cpr@char_a@cpr_str', clip = 'cpr_kol', flag = 0 },
            { at = 7.0, who = 'patient', dict = 'mini@cpr@char_b@cpr_str', clip = 'cpr_kol', flag = 0 },
            { at = 14.4, who = 'medic', dict = 'mini@cpr@char_a@cpr_str', clip = 'cpr_pumpchest', flag = 1 },
            { at = 14.4, who = 'patient', dict = 'mini@cpr@char_b@cpr_str', clip = 'cpr_pumpchest', flag = 1 },
            { at = 18.0, who = 'patient', sound = 'gasp' },
            { at = 18.2, who = 'patient', sound = 'heartbeat_low', seconds = 2.5, say = 'cpr_back' },
        },
    },
}
