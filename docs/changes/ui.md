# Pages, phones, games

**Pages**
- `new page <name> --kind <kind> --look <look>` (was `new ui`, which still works). Kinds: panel, tablet, shop, dialog, and new: inventory with drag and drop, records (police, medics, court), scoreboard, wheel, lock with five puzzles the server checks, toasts with progress bar and key hints, map of the city, signs on walls (price lists, opening hours, posters) that scripts and admins change while the server runs.
- Seven looks that differ in shape, letters and layout: `signs`, `glass`, `noir`, `terminal`, `paper`, `street`, `arcade`. The HUD also shows job, money, player number and a seat belt warning. HUD, loading screen, characters, podcast, emotes, `script --set ui=nui` and the character screen of `new framework` wear them too. `ui wear <look> --into <resource>` changes a finished page, `ui --look all` shows all seven first.
- One kit in `web/kit`: windows, lists, forms, tables, slots, wheel, charts, questions, toasts, sounds made by code, blur of the game behind the page (`glass.js`). Mouse, keyboard and controller in every page, 720p to 4K. React pages use the same style sheets.
- `ui icons <words>` finds line icons in English, German or Spanish, `ui icons add <name> --into <resource>` adds them. `ui map --into <resource>` puts the city map of your own game into a page. `vanilla icons <item>=<model> ... --out <folder>` makes item pictures from your own game.

**Phones**
- `new phone-app <name> --content chat|shop|dating`: one app for LB Phone, GKS Phone, Quasar Smartphone, YSeries, 17Movement, NPWD and src-phone, found at start, or with a phone frame of its own when none runs.
- `new phone-game <name>`: eight complete games (snake, runner, blocks, match three, cards, racing, shooter, quiz) with records the server checks, and duels by turns.
- `new arcade-game <name>`: the same games in a machine that stands in the world and shows the running game on its screen.

**Looking at pages**
- `ui --host lb|gks|qs|yseries|17mov|npwd|frame` shows an app inside that phone, `--scene beach|studio|street-day|street-night|<your screenshot>` puts another picture behind it.
- `ui --hz 60,144,240` compares the same moment at each picture rate; pages that draw all the time are compared without asking. 4K is part of the default sizes.
- New findings: letters cut off, focus rings cut off, holes in a window, contrast over a bright and a dark scene. New steps: `rightclick`, `touch`, `swipe`, `hold`, `down`, `up`, `pad`, `play`, `sound`, `drag ... to`.
- `--edition both` plays both browsers and names what looks different.

**`check`**
- `NUI-RATE`: something moves by a fixed step in every frame. `NUI-GAMEPAD`: the page asks the browser for the controller. `NUI-PARENT`: `GetParentResourceName()` in an app of a phone.

**Guides**: `ui-looks`, `ui-design`, `ui-map`, `ui-sound`, `phone-apps`, `games`.

**When you update**: pages made before keep working as they are. The old files `web/base.css`, `web/dom.js` and `web/fonts` are no longer written; `Config.Sign` became `Config.Accent`.
