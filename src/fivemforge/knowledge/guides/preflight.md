---
title: Before a change goes live: which test it needs, and a small server on this PC for it
summary: fivemforge preflight: levels by changed file, the tests without the game, the local test server, questions in the game, how long a result counts
group: server
keywords: preflight, test before upload, before it goes live, local test server, try it first, does it need testing, tested version, staging
---
`fivemforge preflight` stands between "changed" and "uploaded". It changes nothing and never holds an upload back; it says for each changed resource which test it needs, which file asks for it, and what is proven already for exactly these files.

| Level | Changed | Proof |
|---|---|---|
| none | README, docs, files no manifest loads | nothing to test |
| offline | scripts, pages, tables | `preflight run`: check, test, boot, real, pictures of pages, `db check` |
| server | the manifest, a deleted file | `preflight start`: a real server starts with it and logs no error |
| game | models, clothes, maps, sounds; scripts with a camera, controls, attached props, the mouse | a person sees it |
| players | state bags, voice, entities that change their owner | two players see it |

```
fivemforge preflight
fivemforge preflight run
fivemforge preflight start --ask "Does the door open when you press E?" --at 441,-982,30
fivemforge preflight read --wait 600
fivemforge preflight done
fivemforge preflight stop
```

- `start` makes a small server beside the project, with the changed resources and only what they need, or renews the one of last time. It listens on this PC alone, takes over no setting that is a key, a login, a webhook or an address outside this PC (the answer names what is missing; a webhook inside a script stays and is named as a warning), and is not started when one of its .cfg files says otherwise. **The key:** Cfx.re lets no server start without one. The first `start` names a page and a file under `open_for_them`: open both, the person pastes a free key and saves. Every later test server of this PC takes it from there; a key in the `secrets.cfg` of a test server goes first.
- **The person says what to change from inside the game.** After a no there is a line to type what is wrong, and at the end the game asks for anything else; `/preflight the sign is too low` sends a remark at any time. `read` gives both under `said`, with the place where they stood. With `--wait` it returns as soon as they are done or a script fails; what comes later stands in the next `start` or `read`.
- **The round for an AI, also over MCP:** `start`, open the link under `open_for_them` (it joins the server), for a ped `live ped <model> --wear`, `read --wait 600`, change what they said, the command in `after_a_change` (it asks the same and loads into the running server; a changed asset needs them to join again), `read`. In between it looks for itself: `live shot`, `live errors`, `live where`, each with `--server <test server>`.
- The questions stand in the game, one at a time, Y or N. They come from `--ask`, or from `tests/preflight.json` of the resource: `{"ask": ["Does the door open?"], "commands": ["giveitem {id} water 1"], "at": [441, -982, 30]}`. `{id}` is the number of the player. The person can play alone and close the game; `read` finds the answers in the logs of both sides.
- **Make it quick to try:** `--at` puts the person there, `commands` give what it needs, and the staff menu or test commands this server has skip waiting times (`fivemforge guide from-idea`).
- A result counts for these bytes. One changed byte in a file the game loads, there or in a resource it depends on, makes it old; a changed README does not. Another opinion on the level: `preflight shop --level game`, kept as yours until the files change.
- **Accepted and live: tidy up.** `host push` sends the files of the project, nothing of the test server. Then `preflight done` takes off the test server what the person has accepted, with its line in server.cfg and its cache. What another resource there needs stays (frameworks, libraries), so does what changes the picture, and what has no yes yet; the answer names each. `host test ok` leads there.
- **The same picture as live:** for cars, maps, clothes and peds `start` also brings the resources of your server.cfg that change colours, light or weather (timecycle files, `visualsettings.dat`), named under `for_the_look`. What a script does to weather and light, and the graphics settings of each player, stay different.
- **No restart of FiveM between live and test:** every test server takes the game build, `sv_pureLevel` and the pool sizes of the live one from the server.cfg of the project, also a server of your own (`server create`, `server start`). An answer with `restarts_the_game` names what differs. The server.cfg has to be the current one: `host sync` first.
- **Closing the game** is the work of the AI, too: `preflight stop --game`, or `live quit`. Never close its window: the game then asks the person whether they are sure. Ask before you close it while somebody plays.
- `host plan` names what was not proven. After the upload `host test ok` stays the look on the live server.
- A page counts as proven when `ui` has played a scenario of it or a person has seen it. Without one, `next` is the command that writes the scenario.
- What no local test shows: many players at once, clashes with resources that are not on the test server, encrypted resources, the data of the live database, big and small letters in file names on Linux.
