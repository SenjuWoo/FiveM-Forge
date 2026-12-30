---
title: Which kind of interior: seven ways to go into a building
summary: Walk in from the street, open a building of the game, an interior of the game or of Online, one copy per player, furniture only: what each needs, how hard it is, and people who are invisible inside
group: maps
keywords: interior, which interior, kinds of interiors, seamless interior, walk in without loading, enter a building, teleport into interior, apartment for each player, shell, instance, ipl, mlo or shell, open a building, invisible players in interior, players invisible inside, interiorproxies, invisible inside, begehbar, innenraum
---
Ask two questions first: do people walk in from the street, and does every player see the same room?

| You want | Way | Work | Start |
|---|---|---|---|
| a room the game has already: garage, bunker, club | teleport or its own door; `ipl` or entity sets switch it on | small | `fivemforge data interiors <words>` |
| your own bar, walk in from the street | own interior (MLO) in free space or on an empty lot | middle | `fivemforge new mlo my_bar` |
| the building stands there and its door is painted on | cut the wall and its collision, put an MLO behind | big | `fivemforge guide replace-building` |
| a whole other building | take the old one away with everything that belongs to it, then your own | big | `fivemforge guide replace-building` |
| everybody has his own: flat, motel, garage | one hidden room or a shell, teleport, one bucket for each home | middle | `fivemforge recipe instance` |
| the same room with other furniture | entity sets, or an edit of its map | small | `fivemforge guide mlo-edit` |
| a cellar under a house | own interior below ground, door with a teleport or stairs through a cut in the ground | middle | `fivemforge guide mlo` |

A **shell** is one closed model without rooms: cheap, no portals, the light of the outside world comes in, and furniture is put in by script. Good for hidden copies. An **MLO** has rooms and portals: the game draws only what can be seen, sound and light know they are inside, and people walk in. Good for places in the city.

## With several players

- In an MLO everybody meets everybody. Nothing has to be done for that.
- In hidden copies, each home needs its own routing bucket, else all owners stand in the same room. Things made before a player enters a bucket stay in the old one: `fivemforge guide world`.
- The documentation of OneSync advises against buckets for ordinary interiors; hide people with `NetworkConcealPlayer` there when it is needed.

## People are invisible inside

Look from outside and from inside, with two people. The cause is nearly always in the files of the interior:

| What one sees | Cause |
|---|---|
| people and things vanish behind a door or in one corner | the portal is turned round, too small or missing |
| walls are there, people and props are not | the box of the room or the interior is too small |
| one's own character is dark or gone in one spot | the floor there has no room number or a wrong one |
| everything appears only after a while | the interior is not loaded yet: wait for `IsInteriorReady` before the screen is shown |
| the other one is missing everywhere, blips too | another bucket |

`fivemforge map check <resource>` finds the first three. Leave `interiorproxies.meta` out: advice to add one is old, and a wrong list crashes players.

## On GTA V Enhanced

New interiors crashed players there when this was written (RFC 457 of Cfx.re, open on 2026-12-24). Try an empty one before you build a big one: `fivemforge guide enhanced`.
