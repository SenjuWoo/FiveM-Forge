-- Which animation is heard, and when. One line for each clip; the moments come from fivemforge anim timing.
local HEARD <const> = {
    { 'anim@mp_player_intcelebrationmale@slow_clap', 'slow_clap', { { at = 0.160, name = 'clap' }, { at = 0.376, name = 'clap' }, { at = 0.595, name = 'clap' } } },
    { 'timetable@jimmy@doorknock@', 'knockdoor_idle', { { at = 0.298, name = 'door_knock' } } },
}

for _, heard in ipairs(HEARD) do Cues.add(heard[1], heard[2], heard[3]) end
