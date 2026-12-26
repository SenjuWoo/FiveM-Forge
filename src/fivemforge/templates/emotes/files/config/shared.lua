Config = {
--@if format=own
    Command = 'e', -- /e wave plays, /e alone ends
    MenuKey = 'F5', -- first setting only: players change keys in the game's own key settings
    CancelKey = 'X',
    AcceptKey = 'Y', -- join an emote for two
    AskSeconds = 10, -- how long the question stands
--@end
}

--@if format=rpemotes
-- Names that rpemotes has itself (lean, sit, ...) are replaced by yours, so give yours names of their own.
--@end
-- flag: 1 repeats, 2 stays in the last pose, 0 plays once; add 48 to move only the upper body, so the player can walk.
--@if sounds!=
-- sounds: at is the share of the clip, 0 to 1, at which it is heard; without at a loop runs as long as the emote.
-- The names are those of the resource {{sounds}}; the moments of a clip: fivemforge anim timing dictionary:clip
--@end
-- Length, flag, prop bone and the place of the partner are measured in the files of the game. More: fivemforge anim play <words>
Config.Emotes = {
--@if format=own
    -- Gestures
    { id = 'wave', label = 'Wave', group = 'Gestures', dict = 'anim@mp_player_intcelebrationmale@wave', clip = 'wave', flag = 0 },
    { id = 'wave2', label = 'Wave from afar', group = 'Gestures', dict = 'friends@frj@ig_1', clip = 'wave_a', flag = 0 },
    { id = 'thumbs', label = 'Thumbs up', group = 'Gestures', dict = 'anim@mp_player_intselfiethumbs_up', clip = 'idle_a', flag = 49 },
    { id = 'point', label = 'Point', group = 'Gestures', dict = 'gestures@f@standing@casual', clip = 'gesture_point', flag = 48 },
    { id = 'shrug', label = 'Shrug', group = 'Gestures', dict = 'gestures@f@standing@casual', clip = 'gesture_shrug_hard', flag = 48 },
    { id = 'no', label = 'Shake your head', group = 'Gestures', dict = 'gestures@m@standing@casual', clip = 'gesture_head_no', flag = 48 },
    { id = 'facepalm', label = 'Facepalm', group = 'Gestures', dict = 'anim@mp_player_intcelebrationmale@face_palm', clip = 'face_palm', flag = 0 },
    { id = 'salute', label = 'Salute', group = 'Gestures', dict = 'anim@mp_player_intincarsalutestd@ds@', clip = 'idle_a', flag = 49 },
    { id = 'clap', label = 'Cheer', group = 'Gestures', dict = 'amb@world_human_cheering@male_a', clip = 'base', flag = 1 },
--@if sounds!=
    { id = 'slowclap', label = 'Slow clap', group = 'Gestures', dict = 'anim@mp_player_intcelebrationmale@slow_clap', clip = 'slow_clap', flag = 0, sounds = { { at = 0.160, name = 'clap' }, { at = 0.376, name = 'clap' }, { at = 0.595, name = 'clap' } } },
    { id = 'knock', label = 'Knock on a door', group = 'Gestures', dict = 'timetable@jimmy@doorknock@', clip = 'knockdoor_idle', flag = 0, sounds = { { at = 0.298, name = 'door_knock' } } },
--@else
    { id = 'slowclap', label = 'Slow clap', group = 'Gestures', dict = 'anim@mp_player_intcelebrationmale@slow_clap', clip = 'slow_clap', flag = 0 },
--@end
    { id = 'bow', label = 'Bow', group = 'Gestures', dict = 'anim@arena@celeb@podium@no_prop@', clip = 'regal_c_1st', flag = 0 },
    { id = 'think', label = 'Think', group = 'Gestures', dict = 'misscarsteal4@aliens', clip = 'rehearsal_base_idle_director', flag = 49 },
    -- Standing
    { id = 'crossarms', label = 'Cross your arms', group = 'Standing', dict = 'amb@world_human_hang_out_street@female_arms_crossed@base', clip = 'base', flag = 1 },
    { id = 'guard', label = 'Stand guard', group = 'Standing', dict = 'anim@amb@casino@hangout@ped_male@stand@02b@idles', clip = 'idle_a', flag = 49 },
    { id = 'lean', label = 'Lean on a wall', group = 'Standing', dict = 'amb@world_human_leaning@male@wall@back@foot_up@idle_a', clip = 'idle_a', flag = 1 },
    { id = 'handsup', label = 'Hands up', group = 'Standing', dict = 'missminuteman_1ig_2', clip = 'handsup_enter', flag = 50 },
    { id = 'kneel', label = 'Kneel, hands behind the head', group = 'Standing', dict = 'random@arrests@busted', clip = 'idle_a', flag = 1 },
    { id = 'tools', label = 'Work with a hammer', group = 'Standing', scenario = 'WORLD_HUMAN_HAMMERING' },
    -- Sitting and lying
    { id = 'sit', label = 'Sit on the ground', group = 'Sitting and lying', dict = 'anim@amb@business@bgen@bgen_no_work@', clip = 'sit_phone_phoneputdown_idle_nowork', flag = 1 },
    { id = 'sit2', label = 'Sit with your legs out', group = 'Sitting and lying', dict = 'amb@world_human_picnic@male@base', clip = 'base', flag = 1 },
    { id = 'sleep', label = 'Sleep', group = 'Sitting and lying', dict = 'timetable@tracy@sleep@', clip = 'idle_c', flag = 1 },
    { id = 'passout', label = 'Lie passed out', group = 'Sitting and lying', dict = 'missarmenian2', clip = 'drunk_loop', flag = 1 },
    -- With things
    { id = 'coffee', label = 'Drink coffee', group = 'With things', dict = 'amb@world_human_drinking@coffee@male@idle_a', clip = 'idle_c', flag = 49, prop = { model = `p_amb_coffeecup_01`, bone = 28422 } },
    { id = 'water', label = 'Drink from a bottle', group = 'With things', dict = 'mp_player_intdrink', clip = 'loop_bottle', flag = 49, prop = { model = `prop_ld_flow_bottle`, bone = 60309 } },
    { id = 'burger', label = 'Eat a burger', group = 'With things', dict = 'mp_player_inteat@burger', clip = 'mp_player_int_eat_burger', flag = 49, prop = { model = `prop_cs_burger_01`, bone = 60309 } },
    { id = 'smoke', label = 'Smoke', group = 'With things', dict = 'amb@world_human_smoking@male@male_a@idle_a', clip = 'idle_c', flag = 49, prop = { model = `prop_cs_ciggy_01`, bone = 28422 } },
    { id = 'text', label = 'Look at your phone', group = 'With things', dict = 'cellphone@', clip = 'cellphone_text_read_base', flag = 49, prop = { model = `prop_npc_phone_02`, bone = 28422 } },
    { id = 'call', label = 'Talk on the phone', group = 'With things', dict = 'cellphone@', clip = 'cellphone_call_listen_base', flag = 49, prop = { model = `prop_npc_phone_02`, bone = 28422 } },
    { id = 'clipboard', label = 'Clipboard', group = 'With things', dict = 'amb@world_human_clipboard@male@idle_a', clip = 'idle_c', flag = 49, prop = { model = `p_amb_clipboard_01`, bone = 60309 } },
    { id = 'map', label = 'Read a map', group = 'With things', dict = 'amb@world_human_tourist_map@male@base', clip = 'base', flag = 49, prop = { model = `prop_tourist_map_01`, bone = 28422 } },
    { id = 'box', label = 'Carry a box', group = 'With things', dict = 'anim@heists@box_carry@', clip = 'idle', flag = 49, prop = { model = `hei_prop_heist_box`, bone = 28422 } },
    { id = 'camera', label = 'Take pictures', group = 'With things', dict = 'amb@world_human_paparazzi@male@base', clip = 'base', flag = 49, prop = { model = `prop_pap_camera_01`, bone = 28422 } },
    { id = 'binoculars', label = 'Binoculars', group = 'With things', dict = 'amb@world_human_binoculars@male@base', clip = 'base', flag = 49, prop = { model = `prop_binoc_01`, bone = 28422 } },
    -- Dancing and sport
    { id = 'dance', label = 'Dance', group = 'Dancing and sport', dict = 'anim@amb@nightclub@dancers@crowddance_facedj@hi_intensity', clip = 'hi_dance_facedj_09_v2_male^6', flag = 1 },
    { id = 'dance2', label = 'Dance slowly', group = 'Dancing and sport', dict = 'anim@amb@nightclub@mini@dance@dance_solo@male@var_b@', clip = 'high_center', flag = 1 },
    { id = 'dance3', label = 'Dance silly', group = 'Dancing and sport', dict = 'misschinese2_crystalmazemcs1_cs', clip = 'dance_loop_tao', flag = 1 },
    { id = 'pushups', label = 'Push-ups', group = 'Dancing and sport', dict = 'amb@world_human_push_ups@male@base', clip = 'base', flag = 1 },
    { id = 'situps', label = 'Sit-ups', group = 'Dancing and sport', dict = 'amb@world_human_sit_ups@male@base', clip = 'base', flag = 1 },
    { id = 'yoga', label = 'Yoga', group = 'Dancing and sport', dict = 'amb@world_human_yoga@male@base', clip = 'base_a', flag = 0 },
    { id = 'flex', label = 'Flex', group = 'Dancing and sport', dict = 'amb@world_human_muscle_flex@arms_at_side@base', clip = 'base', flag = 1 },
    -- For two
    { id = 'handshake', label = 'Shake hands', group = 'For two', dict = 'mp_ped_interaction', clip = 'handshake_guy_a', flag = 0, partner = { dict = 'mp_ped_interaction', clip = 'handshake_guy_b', right = -0.01, front = 1.17, heading = 180.0 } },
    { id = 'hug', label = 'Hug', group = 'For two', dict = 'mp_ped_interaction', clip = 'hugs_guy_a', flag = 0, partner = { dict = 'mp_ped_interaction', clip = 'hugs_guy_b', right = -0.01, front = 1.17, heading = 180.0 } },
    { id = 'kiss', label = 'Kiss', group = 'For two', dict = 'mp_ped_interaction', clip = 'kisses_guy_a', flag = 0, partner = { dict = 'mp_ped_interaction', clip = 'kisses_guy_b', right = -0.01, front = 1.17, heading = 180.0 } },
    { id = 'highfive', label = 'High five', group = 'For two', dict = 'mp_ped_interaction', clip = 'highfive_guy_a', flag = 0, partner = { dict = 'mp_ped_interaction', clip = 'highfive_guy_b', right = -0.01, front = 1.17, heading = 180.0 } },
    { id = 'give', label = 'Hand something over', group = 'For two', dict = 'mp_common', clip = 'givetake1_a', flag = 0, partner = { dict = 'mp_common', clip = 'givetake1_b', right = 0.02, front = 0.93, heading = 180.0 } },
--@else
    { id = 'my_kneel', label = 'Kneel, hands behind the head', dict = 'random@arrests@busted', clip = 'idle_a', flag = 1 },
    { id = 'my_tools', label = 'Work with a hammer', scenario = 'WORLD_HUMAN_HAMMERING' },
--@if sounds!=
    { id = 'my_knock', label = 'Knock on a door', dict = 'timetable@jimmy@doorknock@', clip = 'knockdoor_idle', flag = 0, sounds = { { at = 0.298, name = 'door_knock' } } },
--@end
    { id = 'my_box', label = 'Carry a box', dict = 'anim@heists@box_carry@', clip = 'idle', flag = 49, prop = { model = `hei_prop_heist_box`, bone = 28422 } },
    { id = 'my_highfive', label = 'High five', dict = 'mp_ped_interaction', clip = 'highfive_guy_a', flag = 0, partner = { dict = 'mp_ped_interaction', clip = 'highfive_guy_b', right = -0.01, front = 1.17, heading = 180.0 } },
--@end
}

Config.Walks = {
--@if format=rpemotes
    { id = 'my_swagger', label = 'My swagger', set = 'move_m@swagger@b' },
--@else
    { id = 'arrogant', label = 'Arrogant', set = 'move_f@arrogant@a' },
    { id = 'brave', label = 'Brave', set = 'move_m@brave' },
    { id = 'business', label = 'Business', set = 'move_m@business@a' },
    { id = 'casual', label = 'Casual', set = 'move_m@casual@a' },
    { id = 'depressed', label = 'Depressed', set = 'move_m@depressed@a' },
    { id = 'drunk', label = 'Drunk', set = 'move_m@drunk@slightlydrunk' },
    { id = 'gangster', label = 'Gangster', set = 'move_m@gangster@generic' },
    { id = 'heels', label = 'Heels', set = 'move_f@heels@c' },
    { id = 'hurry', label = 'Hurry', set = 'move_m@hurry@a' },
    { id = 'injured', label = 'Injured', set = 'move_m@injured' },
    { id = 'muscle', label = 'Muscle', set = 'move_m@muscle@a' },
    { id = 'posh', label = 'Posh', set = 'move_m@posh@' },
    { id = 'sassy', label = 'Sassy', set = 'move_m@sassy' },
    { id = 'swagger', label = 'Swagger', set = 'move_m@swagger' },
    { id = 'tired', label = 'Tired', set = 'move_m@tired' },
--@end
}
