# knowledge

**Ask in your own words**
- `fivemforge atlas "<word or idea>"`: what a word means and how a thing is made for FiveM, in the words of beginners. 155 entries, from "resource" and "ytyp" to "bakery", "casino", "zombies" and "flappy bird on the phone": what it is, what the forge does for you, what is hard, what costs money or needs a permission, an example, the commands in order, the mistakes. An idea is taken apart: "a bar where I can play guitar" answers with its parts. German and Spanish work.
- `atlas tree <question>`: eleven decisions, for example which kind of interior, which way for a sound, what is broken. `atlas picture <name>`: six drawings in text, such as how a resource, server and client hang together.
- `fivemforge find "<what it is>"`: props, people, vehicles, weapons, animations, sounds, effects, icons, colours, bones, keys, places, zones, flags and more by what you call them: "a big red neon sign", "sound of a cash register", "mann der an der wand lehnt". With the size of a prop, the line of code and the command that makes its picture. `--size 1-2.5` and `--kind` narrow it.
- `guide <word>` says when it guesses (`meant`), and leads to the atlas for a word that has no guide. `catalog items bread` works in the folder you stand in. `context` says what to try when a name is found nowhere.

**New guides**
- To begin: `start-here`, `cannot-connect` (everybody, only friends, one person), `hosting`, `git-basics`, `rules-and-listing` (what the platform licence of September 2026 allows, the entry in the server list).
- To run a city: `economy` (what an hour of work is worth, signs of inflation, the queries that show them), `moderation`.
- To build: `interior-kinds` (which of six ways, and why players are invisible inside), `replace-building`, `map-animation`, `map-fields` (far models, extents, rooms, lamps seen from far, grass through the floor), `island` (Cayo Perico, roads without traffic, own land), `animation-make`, `sound-design`.
- New sections: screens in the world (writing on a television), natives that surprise, props that break or swing, hard numbers of traffic and network.
- `lookups` and `context` are written new and start with what to type.

**New tables and more in the old ones**
- Weathers, face features, limits of the game, file types, relationship groups, firing patterns, combat attributes, audio flags, light flashiness, extensions of a model, scenario flags, bound types. Camera shakes: 92 instead of 23. Pools with their size and what they hold. What effects, scenarios, timecycles, shakes and ped flags are used for.

**Corrected**
- Which way a model faces: +Y is its front, +X its right side. `asset info` said it the wrong way round.
- The ray cast example took a miss for a hit; state bag handlers get a player index on the client and a server id on the server; escrow exists on Enhanced since December 2026; one place says how heavy a car may be.
- `explain` knows `Connection timed out`, `Failed to getinfo server` and `Couldn't load resource`.

**For developers of the forge**
- Every command line in guides, atlas and routes is checked against the real options (`tests/lines.py`), every code block runs or is read by its language, guides of a framework run with it (`runs: qbox`). Guides have at most 9,000 characters; the longer ones are named in `tests/test_guide_lines.py`.
- Numbers in the readme and the documents are counted by `tests/test_counts.py`.
