# Gallery: 24 things made only with the forge

Every picture shows files the commands beside it wrote: pages in a browser over a drawn street, models and rooms rendered from the finished game files. None was taken in the game, and none shows a model of the game except where the text says so.

To make one yourself, open a shell in an empty folder and run its lines. `sources` is the folder [`docs/gallery/sources`](gallery/sources): the drawings, meshes and room plans behind some of them, small files you may use as you like. Models and rooms need Blender for their pictures: `fivemforge setup assets`.

## Interfaces

### 1. A shop with a basket, printed look

![A shop on cream paper with tabs, a search field, three tools with prices and a basket with a total](gallery/shop.jpg)

The server knows prices, stock and money; the page only asks. `--look` changes the clothes of the same shop.

```
fivemforge new page corner_shop --kind shop --look paper
fivemforge ui corner_shop --out pictures --size 1920x1080
```

### 2. An inventory with drag and drop

![A black and gold inventory: the player's bag on the left, a bottle of water with its actions in the middle, a crate on the right](gallery/inventory.jpg)

Drag, split and give with mouse or keys. Weights and amounts are decided on the server.

```
fivemforge new page pockets --kind inventory --look noir
fivemforge ui pockets --out pictures --size 1920x1080
```

### 3. Files for police, medics and a court

![Police files in a dark blue terminal look: a list of people with status, and the open file of one of them](gallery/records.jpg)

One page for police, medics and a court. One of the names is an attack from the test; it is shown as text, as it should be.

```
fivemforge new page case_files --kind records --look terminal
fivemforge ui case_files --out pictures --size 1920x1080
```

### 4. Five lock puzzles the server checks

![A dark card over a blurred street: pick the lock, lift each pin until it trembles](gallery/lock.jpg)

Pins, wires, codes and more. The server starts the puzzle, measures the time and decides.

```
fivemforge new page door_lock --kind lock --look glass
fivemforge ui door_lock --out pictures --size 1920x1080
```

### 5. A radial menu

![A black radial menu with six fields, one of them bright yellow](gallery/wheel.jpg)

Six fields, with mouse, keys or controller.

```
fivemforge new page quick_menu --kind wheel --look street
fivemforge ui quick_menu --out pictures --size 1920x1080
```

### 6. Price lists and posters on walls, changed while the server runs

![A poster of a pier with a ferris wheel at sunset: Del Perro Pier, free entry all summer](gallery/sign.jpg)

Posters, price lists, opening hours and timetables for walls, changed while the server runs.

```
fivemforge new page wall_signs --kind sign --look signs
fivemforge ui wall_signs --out pictures --size 1920x1080
```

### 7. A phone app for seven phones

![A phone at the edge of the screen with a form: who are you, with a drawn portrait, name, age and interests](gallery/phone.jpg)

The same app goes into the phones people use, or into a frame of its own.

```
fivemforge new phone-app meet_up --content dating
fivemforge ui meet_up --out pictures --size 1920x1080 --host frame
```

### 8. Eight games with records, on the phone

![A phone with pocket games: Snake with a play button, duels and a list of records](gallery/game.jpg)

Eight games with records and duels between players.

```
fivemforge new phone-game pocket_games
fivemforge ui pocket_games --out pictures --size 1920x1080 --host frame
```

### 9. An arcade machine that plays

![An arcade screen with a racing game seen from above](gallery/arcade.jpg)

The same games on a machine in the city, with a picture for the people who stand beside it.

```
fivemforge new arcade-game star_cabinet
fivemforge ui star_cabinet --out pictures --size 1920x1080
```

### 10. A loading screen

![A loading screen: a motorway at night, the progress on a green road sign](gallery/loading.jpg)

The progress is a road sign; a tip and a music player are on it too.

```
fivemforge new loading-screen city_lights
fivemforge ui city_lights --loadscreen --out pictures --size 1920x1080
```

### 11. A HUD every player arranges

![The parts of a HUD on the screen while a player moves them to other places](gallery/hud.jpg)

Every player moves the parts, makes them larger, or takes them away.

```
fivemforge new hud street_hud --look arcade
fivemforge ui street_hud --out pictures --size 1920x1080
```

### 12. Who is online

![A glass panel with 17 players, their jobs and ping, and the number of police, medics and mechanics](gallery/scoreboard.jpg)

Who is online, with the numbers people ask for: police, medics, mechanics.

```
fivemforge new page city_roll --kind scoreboard --look glass
fivemforge ui city_roll --out pictures --size 1920x1080
```

## Cars

### 13. A supercar without a model

![A red supercar from the front and from behind with open doors](gallery/supercar.jpg)

No model needed: `--body` draws one of ten kinds with doors, seats, glass, collision and levels of detail.

```
fivemforge vehicle new comet_nova --body supercar --label "Nova" --picture nova.png
```

### 14. A pickup, tuned in words

![A red pickup from the front and from behind with open doors and an empty bed](gallery/pickup.jpg)

The words after `--want` become numbers of the handling, and the answer shows both.

```
fivemforge vehicle new ranch_hand --body pickup --want "more grip, less top speed" --picture pickup.png
```

### 15. A van with a livery

![A dark green van with waves in yellow, orange and red and the words Vespucci Surf](gallery/van.jpg)

The picture was painted on the sheet that `vehicle livery surf_van --template sheet.png` draws.

```
fivemforge vehicle new surf_van --body van --out .
fivemforge vehicle livery surf_van sources/van_livery.png --picture van.png
```

### 16. Tuning parts drawn to fit the car

![The same red coupe three times: with a race wing, with a splitter, with side skirts](gallery/tuned.jpg)

The parts are drawn on the car itself and show up in the tuning menu.

```
fivemforge vehicle new street_coupe --body coupe
fivemforge vehicle part street_coupe --generate race_wing,splitter,skirts --picture parts.png
```

## Places and things

### 17. A record store with a listening room

![A record store with brick walls, crates of coloured records and a counter](gallery/store.jpg)

Rooms, walls and lamps from one small text file. It has no furniture of the game in it.

```
fivemforge map mlo sources/record_store.json --out record_store
fivemforge map view record_store --out pictures --size 1280
```

### 18. A loft on two floors

![A loft with a kitchen counter, a wooden table and stairs with a railing](gallery/loft.jpg)

Two floors, with stairs a player can walk up.

```
fivemforge map mlo sources/loft.json --out harbour_loft
fivemforge map view harbour_loft --out pictures --size 1280
```

### 19. A market stall as a prop with collision

![A market stall with a red and white awning and three crates of fruit](gallery/stall.jpg)

A mesh becomes a prop with collision.

```
fivemforge map prop sources/market_stall.obj --out market_stall
fivemforge asset view market_stall/stream/market_stall.ydr --out pictures --size 900
```

### 20. A bench people can walk around

![A wooden bench beside a stone planter](gallery/bench.jpg)

Collision follows the shape: nobody hangs in the air beside it.

```
fivemforge map prop sources/bench.obj --out park_bench
fivemforge asset view park_bench/stream/bench.ydr --out pictures --size 900
```

## People

### 21. A drawing as a tattoo

![A grey dummy with a compass rose on the chest](gallery/tattoo.jpg)

A drawing with a clear background is all it takes. Drawn on a dummy, in the game it is on the skin.

```
fivemforge tattoo build sources/compass_rose.png --place chest --out ink
```

### 22. An animation for two, from poses in words

![Eight moments of two dummies who shake hands, from the front and from the side](gallery/handshake.jpg)

Two animations that fit together, with the line for an emote menu and the moments for the sounds.

```
fivemforge anim make handshake --dict me@emotes_01 --out my_emotes
fivemforge anim preview my_emotes/stream/me@emotes_01.ycd:handshake
```

## Money and shop windows

### 23. An economy played for months before the server opens

![A page with four numbers and a chart: the money of a player over 120 days](gallery/economy.jpg)

Players are invented, the same for the same seed: made to compare two designs.

```
fivemforge economy new my_economy.json
fivemforge economy my_economy.json --days 120 --out economy
```

### 24. The cover of a store page, from the resource itself

![A cover picture with the title Pawnshop over the page of the shop](gallery/sale.jpg)

The cover is one of the files `--shop` writes, beside the zip, the texts and a page of what was checked.

```
fivemforge new page pawnshop --kind shop --look paper
fivemforge package pawnshop --shop --store "Night Market" --license personal
```

## Seen in the game?

A picture from Blender or a browser shows the file, not the game. `fivemforge probe golden` makes one sample of every kind for a run of fifteen minutes in the game, and `fivemforge probe proven` says which kinds worked there: `fivemforge guide proof golden-results`.
