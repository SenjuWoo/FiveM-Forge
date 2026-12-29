---
title: Interfaces that look made for a game
summary: Rules for size, colour, type, motion, words and places on the screen, and how to judge your own screenshots
group: ui
keywords: design, look, style, colors, font, typography, contrast, ui scale, ultrawide, 1440p, animation, reduced motion, accessibility, ugly ui, modern ui, glassmorphism, theme, icons, wcag
---
A page is read in a second, over a moving picture, from two metres away. That decides most questions.

## Before the first line

Write down three things: what the player wants from this page, what they do most often in it, and one idea from the world of the server that gives it a face. The templates use road signs: enamel colours, a white line inside the edge, a condensed highway typeface, a dashed lane as progress bar. A pawn shop can be paper tickets, a police computer a green table on black, a phone a phone. With an idea every later question has an answer; without one the page becomes the same dark box with a purple gradient as everywhere.

Then choose once and write it as CSS variables: three surface colours, one accent, one colour for danger, two fonts, one corner radius, three spacings. Everything else uses these.

## Size

- Give `html` a font size that follows the screen, and everything else `rem`: `font-size: max(12px, min(100vh / 67.5, 100vw / 100))` is 16 px at 1080p and the same share of the screen at 1440p. Let players change it: multiply with a `--ui-scale`.
- Text at 1080p: 16 px and up for reading, never below 12. Numbers one glances at (speed, money, time) three times as big.
- Ultrawide screens: keep everything in the centred 16:9 part (`max-width: 177.78vh; margin: auto`), as the game does.
- Leave the edge free: the game keeps about 2.5 percent, and players can move that border. The minimap is at the bottom left, messages above it, the help text at the top left, weapon and money at the top right.
- Check with long words: German is a third longer than English. Boxes grow, or text wraps; nothing is cut.

## Colour

- The background is the game: white sky, black night, neon. Text needs a plate behind it, or an outline as a last resort. 4.5:1 for text, 3:1 for big text and icons. `fivemforge ui` measures it over a bright and a dark scene.
- One accent, for the thing to press. Red only for danger, and never colour alone: add a word or a symbol.
- Blurred glass: `backdrop-filter` cannot see the game. Blur the whole game with `Page.blur(true)` (`TriggerScreenblurFadeIn`), or draw the game behind the plate with `kit/glass.js` (Legacy). `fivemforge guide ui-looks#blur`.

## Type and icons

- Two families at most: one with character for titles and numbers, one quiet for text. Ship them as woff2, with the scripts your players write in (Latin alone breaks Polish and Russian names).
- Numbers that change sit in digits of one width: `font-variant-numeric: tabular-nums`.
- Icons are drawn (SVG strokes in one weight), not emoji: those look different on every PC. An icon alone needs an `aria-label` and a meaning everybody knows.

## Behaviour

- The first thing to press has the focus when the page opens. Tab and the arrow keys reach everything, Enter presses, Escape goes one step back, and at the first step closes. The focus is always visible.
- Say what a button does: "Buy for $12", not "OK". When something cannot be done, the button stays and says why.
- After a press, something changes within 100 ms, even if the server takes a second. No double purchase: the button is off until the answer is there.
- Empty and broken states are part of the page: "No vehicles in this garage yet", "The shop did not answer. Try again."
- A question before what cannot be undone, and only there.

## Motion

120 to 200 ms, `ease-out`, `transform` and `opacity` only. Motion shows where something comes from; it never makes the player wait. Nothing moves without a reason: no pulsing, no floating particles. Honour `prefers-reduced-motion` and offer the switch in your settings, since few players know the one of Windows.

## Judge your pictures

Open every picture `fivemforge ui` names, at full size, and ask:

1. Do I see within a second what this is and what to press?
2. Is there one strongest thing, or do five of them shout?
3. Do edges line up? Are equal things equally far apart?
4. Is there anything I would not miss? Remove it.
5. Does it still read at 1280x720, and does it look lost at 3440x1440?
6. Would I know from this picture which server it is?

A finding you can measure is reported by the command. These six it cannot see. Change, take the picture again, and compare; three rounds are normal.
