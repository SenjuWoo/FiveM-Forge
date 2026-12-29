Config.Distance = 40.0 -- metres from which a sign is there
Config.Most = 3 -- signs shown at the same time, the nearest first: each one is a page of its own and costs memory
Config.Sharp = 1024 -- pixels of the longer side; 2048 for a large sign people stand right in front of
Config.Night = 150 -- how bright the signs are from 21 to 6 o'clock; 255 = like a lamp
Config.Place = false -- true adds /{{ident}}_here <id>: look at a wall, and the sign hangs there for you, with its line for this file in the F8 console

-- `coords`: the middle of the sign and the direction it faces. `width` and `height` in metres.
-- What stands on it: title, sub, icon (`fivemforge ui icons <word>`), and one of rows, text or image. The letters grow until they fill the sign.
-- Other scripts change it while the server runs, see the README. These three are examples: hang them where you want them.
Config.Signs = {
    prices = {
        coords = vector4(24.3, -1344.0, 31.2, 270.0), width = 2.4, height = 1.35,
        title = 'Today', icon = 'coffee',
        rows = {
            { 'Coffee', '$4' },
            { 'Doughnut', '$3' },
            { 'Hot dog', '$6' },
            { 'Ice cream', 'sold out', 'bad' }, -- the third one is a colour: good, bad or warn
        },
        note = 'Pay at the counter',
    },
    hours = {
        coords = vector4(27.9, -1351.6, 30.6, 180.0), width = 0.8, height = 1.1,
        title = 'Open', sub = 'every day',
        text = '6:00 to 23:00',
        note = 'No bicycles inside',
    },
    poster = {
        coords = vector4(31.6, -1351.6, 31.0, 180.0), width = 1.2, height = 1.8,
        title = 'Del Perro Pier', sub = 'Free entry all summer',
        image = 'pictures/poster.svg', -- your own file in web/pictures/, best in the shape of the sign
    },
}
