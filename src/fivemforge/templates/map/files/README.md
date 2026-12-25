# {{title}}

Props, lamps and parked cars, described in `map.json`.

1. Change `map.json`. Positions are world coordinates in metres, `heading` is in degrees. `"import": ["file.xml"]` takes over a Menyoo, Map Editor or ymap file, `"remove"` takes away props of the game.
2. `fivemforge map build map.json --out .` writes the ymap, the ytyp and the manifest into `stream/`.
3. `ensure {{name}}` in `server.cfg`.

After a change: restart the resource while no player is near, or reconnect. New models in the ytyp need a reconnect.
