# {{title}}

`/meet <id>` asks another player to come over. If they accept in time, the place is marked on their map. The server reads the position itself and only sends it after both agreed.

## Install

1. Copy the folder `{{name}}` into `resources`. `src/`, `tests/` and the files for npm are not needed on the server.
2. Set the command and the times in `config.json`.
3. Add `ensure {{name}}` to `server.cfg`.

Needs a FiveM server with OneSync. Texts are in `locales/`, the language is set for the whole server: `setr ox:locale de` in `server.cfg`.

## Change it

Needs Node 22.18 or newer. The server runs `dist/`, so build before you restart the resource and keep `dist/` under version control.

```sh
npm ci
npm run watch    # builds dist/ on every change
npm run check    # types, build, tests
```

| Folder | What |
|---|---|
| `src/shared/events.ts` | every network event with its values; both sides are checked against it |
| `src/server` | rules and checks; what a client sends is `unknown` until it is checked |
| `src/client` | what the player sees |
| `tests` | runs the built server script on Node against a small stand-in for FXServer |
