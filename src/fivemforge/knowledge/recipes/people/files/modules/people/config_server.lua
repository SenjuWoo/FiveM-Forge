-- What people say. Every conversation begins at `start`.
-- An answer: text; goes = the next part (left out: the conversation ends); says = a short message;
--   needs = who may choose it (modules/conditions); price and reward (modules/reward); every = seconds until the same person may choose it again.
Config.Talk = {
    marlon = {
        start = {
            text = 'You look like somebody who finds things. I need scrap metal, and I pay for it.',
            answers = {
                { text = 'Here are five pieces.', price = { items = { metalscrap = 5 } }, reward = { cash = 150 }, goes = 'thanks' },
                { text = 'What do you need it for?', goes = 'story' },
                { text = 'Could you spare a drink?', reward = { items = { water = 1 } }, every = 24 * 3600, says = 'There you go.' },
                { text = 'Not today.' },
            },
        },
        story = {
            text = 'A plane. Do not laugh. The wings are nearly finished.',
            answers = { { text = 'Good luck with that.', goes = 'start' } },
        },
        thanks = {
            text = 'One wing closer to the sky.',
            answers = { { text = 'I have more.', goes = 'start' }, { text = 'Goodbye.' } },
        },
    },
}
