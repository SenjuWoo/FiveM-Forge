# {{title}}

A podcast player in the game: shows and their episodes, from files in the resource or web links. It picks up each episode where the player stopped, keeps their speed, skips 15 seconds back and forward, and plays the next episode when one ends.

The player chooses shows with the mouse, the arrow keys or a controller, and picks size and language like every page of this resource.

## Needs

Nothing. It runs alone; no framework.

## Install

1. Put the folder into `resources`, and `ensure {{name}}` in `server.cfg`.
2. Put the episodes into `web/audio/` and list them in `config/client.lua`.

## Use

| | |
|---|---|
| `/{{ident}}` | open your podcasts |
| `exports['{{name}}']:open()` | open the page from a script |
| `exports['{{name}}']:open('mornings', 'ep2')` | open it on an episode, playing |
| `exports['{{name}}']:close()` | close it |

All of these work on the client.

## Settings

| Setting in `config/client.lua` | What it does |
|---|---|
| `Config.Shows` | the shows, their title and author, and the episodes of each: `id`, `title` and `file` (a file in `web/audio/`) or a full `https://` link |
| `Config.Locale` | the language of the client messages: a file in `locales/` |
| `Config.Languages` | the languages a player can choose on the page |

Where a player stopped is kept on their PC for each episode, so it is still there after a reconnect or another session.
