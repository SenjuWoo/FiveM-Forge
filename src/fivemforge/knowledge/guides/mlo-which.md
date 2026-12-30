---
title: Which kind of interior do I need
summary: One page to choose: ready furnished, from your own model, behind a wall of the game, far away with a key press, one for every player, or one of the game
group: maps
keywords: interior, mlo, shell, ipl, housing, instance, which, choose, start, apartment, teleport, routing bucket
---
Say what you want in one of these lines and run the command. All of them end in the same place: a resource with rooms, that `map view` shows and `map check` judges.

| You want | Take | Command |
|---|---|---|
| a bar, shop, police station, house ... and have no model | a furnished one by name | `fivemforge map mlo --kind bar --out resources/abc_bar`, `fivemforge guide mlo-ready` |
| rooms after your own plan | a description | `fivemforge new mlo abc_place`, `fivemforge guide mlo` |
| the house you modelled or bought as a model | import | `fivemforge map mlo --from house.glb`, `fivemforge guide mlo-from-model` |
| to walk in through a closed door of the city | an opening in a building of the game | `fivemforge map open <x> <y> <z>`, `fivemforge guide mlo-open` |
| a house on free ground, or in place of another | place it | `fivemforge map place <interior> <x> <y> <z> --out <resource>` |
| other furniture, lamps, doors in an interior you have | change it | `fivemforge map edit`, `fivemforge guide mlo-edit` |
| an interior the game has already | none to build | `fivemforge data interiors office`, `fivemforge guide interiors` |

## Door or key press

- **A real door**: nothing loads, police and shots go through, everybody sees everybody. It needs room behind the wall, and the building of the game is changed, which can clash with another map (`fivemforge map merge` tells).
- **A key press** (`--instance`): the room lies far away under the map. Any size behind any door, no clash. Nobody can shoot in from the street.
- **Everybody alone** (`--instance --private`): one interior, a routing bucket for each player. Right for flats and motels: one flat serves a hundred players.

## A shell

A shell for housing is one empty model, spawned high in the air for a player by a housing script. It has no rooms, so no portals, no own light by room and no sound of its own, and everything in it is always drawn. Take one only when your housing script asks for shells. Everything else is better as an interior: `fivemforge map mlo --kind house --out resources/abc_flat`, then `map place ... --instance --private`.

## How large

Rooms of the game are small: 23 objects and 14 lamps in the middle one. A bar of 11 x 8 m feels full with 20 people. Large halls need height as well (4 m and more) and a wall that cuts the view, or everything is drawn at once. `fivemforge map budget <resource>` compares.
