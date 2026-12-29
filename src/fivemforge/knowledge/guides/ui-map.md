---
title: The city on a page
summary: A map to drag and zoom with pins, waypoints and the own position, and where its picture comes from
group: ui
keywords: map, city map, nui map, pins, waypoint, SetNewWaypoint, gps, marker, zoom, satellite, dispatch map, minimap picture, tiles, coast
---
`fivemforge new page <name> --kind map` makes a map with places from `config/map.lua`: drag, wheel, arrow keys, controller, a list to search, and a waypoint with one press.

## Picture

At first the page draws the coast itself, small and sharp at every size. The map of the pause menu looks better, but belongs to the game: the forge ships none and takes it out of yours.

```
fivemforge ui map --into <resource>            writes web/map.webp from your own game
```

An own drawing works too: replace `web/map.webp`, and set the corners it shows, in metres of the game, at the top of `web/kit/map.js`.

## In a page of your own

```js
import { cityMap } from "./kit/map.js";
const map = cityMap({
  pins: [{ id: "bank", x: 149.9, y: -1040.5, label: "Bank", icon: "building-bank" }],
  pick: (pin) => post("waypoint", { x: pin.x, y: pin.y }),
  picture: "map.webp",                          // leave it out: the coast is drawn
  words: { in: "Closer", out: "Further", me: "You" },
});
```

`map.me({ x, y, heading })` shows the player; send it a few times a second while the page is open, not every frame.

- The game counts metres: x to the east, y to the north. A page counts pixels downwards. `kit/map.js` turns y around; do it once, not in every pin.
- `SetNewWaypoint(x, y)` takes two floats. Check both in the callback: a page can send anything.
- Positions of other players are a secret the server keeps. Send only those the viewer may see, never all to be filtered in the page.
- The minimap in the corner is another thing: `fivemforge guide minimap-scaleform`.
