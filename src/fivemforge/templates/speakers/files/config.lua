Config = {}

-- What a DJ or the owner of a music box goes through, in this order. Your own stations work by their RADIO_ name too.
Config.stations = {
--@if station!=RADIO_02_POP
    '{{station}}',
--@end
    'RADIO_02_POP',
    'RADIO_01_CLASS_ROCK',
    'RADIO_03_HIPHOP_NEW',
    'RADIO_07_DANCE_01',
}

-- Speakers that are always there. `prop`: the model to put there; without it only the sound, for a speaker the map has already.
-- `dj`: where somebody changes the station; `ace`: who may, in server.cfg: add_ace group.admin {{name}}.dj allow
Config.places = {
--@if place=shop
    { name = 'shop', station = '{{station}}', at = vector3({{at}}), heading = 0.0, prop = `prop_boombox_01` },
--@end
--@if place=club
    { name = 'club', station = '{{station}}', at = vector3({{at}}), heading = 0.0, prop = `prop_speaker_06`, dj = vector3({{at}}), ace = '{{name}}.dj' },
--@end
}

-- A music box to put down: /musicbox, again to pick it up, /musicbox next for the next station.
-- `each`: so many for one player, `all`: on the whole server.
--@if place=box
Config.box = { command = 'musicbox', prop = `prop_boombox_01`, each = 1, all = 32 }
--@end
--@if place!=box
Config.box = nil -- { command = 'musicbox', prop = `prop_boombox_01`, each = 1, all = 32 }
--@end
