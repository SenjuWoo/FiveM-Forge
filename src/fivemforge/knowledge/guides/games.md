---
title: Games in a page: phone, arcade machine, minigame
summary: The game kit: steps, input, score, sound, sprites from letters, records and duels the server checks, and a machine in the world that shows the game
group: ui
keywords: game, arcade, arcade machine, cabinet, phone game, snake, tetris, flappy, runner, blocks, match three, blackjack, racing, shooter, quiz, trivia, canvas, requestAnimationFrame, delta time, highscore, leaderboard, dui, render target, CreateDui
---
```
fivemforge new phone-game <name> --game all          an app with eight games
fivemforge new arcade-game <name> --game racer       a machine in the city
```

`snake`, `runner` (over rooftops), `blocks`, `match` (gems in rows), `cards` (twenty-one), `racer` (traffic from above), `shooter`, `quiz` with your own questions. Records, duels and events for prizes are in both.

## Speed

A page draws as often as the screen of the player: 60, 144 or 240 times a second. `x += 3` in every picture makes the game four times as fast on the best screen, and its records worthless. Two ways are right:

- steps of one length: collect the time that has passed, and compute 1/60 second at a time. `kit/arcade.js` does this.
- for a simple movement: `x += speed * seconds`, with the seconds since the last picture.

`fivemforge ui <resource> --hz 60,144,240` shows the same moment at each rate and reports a page that moves faster on a faster screen.

## A game

```js
// web/games/catch.js
let x, drop;
export default {
  reset(api) { x = 180; drop = { x: api.roll(360), y: 0 }; },
  update(dt, input, api) {                       // always 1/60 second
    x = Math.min(330, Math.max(30, x + input.x * 260 * dt));
    drop.y += 220 * dt;
    if (drop.y < 560) return;
    if (Math.abs(drop.x - x) > 40) return api.over();
    api.score += 10;
    api.burst(drop.x, 560, "#ffd23f");
    api.sfx(520, 780, 0.09);
    drop = { x: api.roll(360), y: 0 };
  },
  draw(g) {                                      // 360 wide, 600 high
    g.fillStyle = "#16202e"; g.fillRect(0, 0, 360, 600);
    g.fillStyle = "#ffd23f"; g.fillRect(drop.x - 8, drop.y - 8, 16, 16);
    g.fillStyle = "#ffffff"; g.fillRect(x - 35, 570, 70, 10);
  },
};
```

Then one line in `web/games/index.js`, one in `config/games.lua`, a name and a line of help in `locales/`.

| `input` | |
|---|---|
| `x`, `y` | -1, 0 or 1: arrows, WASD, controller |
| `a`, `b` | held: space or A, shift or LB |
| `pressed` | a set of what went down in this step: `left`, `right`, `up`, `down`, `a`, `b`; a swipe counts as a direction |
| `point`, `tap` | where the finger or mouse is held, and where it was let go |

| `api` | |
|---|---|
| `roll(n)` | a whole number below n. From a seed: both sides of a duel get the same game. Never `Math.random()` |
| `score`, `over()` | points; the end of the round |
| `burst`, `float`, `shake` | sparks, a text that rises, the picture shakes |
| `sfx(from, to, seconds, wave, loud)` | a tone that slides |

`sprite(["..##..", ".#..#."], { "#": "#fff" })` from the same kit makes a picture out of letters. A `demo(input, step, api)` that presses the keys itself runs on the glass of a machine nobody plays, and lets `fivemforge ui` play the game: `{"play": 3000}` in a scenario.

Make it feel right before it gets bigger: something answers every press at once, the first ten seconds teach the rule, every loss is the player's own fault.

## Records and cheating

The game runs on the PC of the player, so its score is a wish. The server starts the round, knows its length, and refuses more than `head + perSecond * seconds` from `config/games.lua`. Measure what a good player reaches and leave a third above it. That stops invented numbers, not a program that plays. Games with something to win belong on the server: `cards` and `quiz` send only moves (`api.ask`) and never see the next card or the right answer.

`'<name>:finished'` (src, game, score, record) and `'<name>:decided'` (duel, score) tell your other server scripts; give prizes there, after your own check.

## A machine in the world

`arcade-game` builds the cabinet near the player, makes a browser for its glass (`CreateDui`), draws it into the render target of the glass (`RegisterNamedRendertarget`), and sends what the player does to those who stand around. `/<name>_place snake classic` puts one where you stand.

- The glass of a model has one target: machines of the same model show the same picture. The five bodies in `config/cabinets.lua` have their own.
- A browser in the world costs memory. Only near machines have one.
- `fivemforge ui` shows the page and the glass, `fivemforge test` the seats and the money. How the machine stands and shines only the game shows.
