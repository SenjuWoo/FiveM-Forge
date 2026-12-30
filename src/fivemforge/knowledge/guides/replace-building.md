---
title: Open or replace a building of the city
summary: Find the files of a building, cut a door into it or take the whole building away, with its distant models, collision, lights and shadows, and test it from near and far
group: maps
keywords: replace a building, open a building, cut a wall, painted door, remove a building, delete a building, own building, lsc building, police station replace, hd map, lod still visible, building flickers, invisible wall, ghost building, gebäude ersetzen, reemplazar edificio
---
A building of the city is not one thing: the near model, two or three distant ones, collision, lights, and shapes that hide what is behind it. All have to agree, else a ghost of the old building stays.

1. **Look what is there**:

   ```
   fivemforge vanilla at 440 -985 --radius 40
   ```

   It lists the models, their files and distant models. In the game, on a dev server: `fivemforge live look` names what is at the crosshair.
2. **Decide**: a door only (next section) or the whole building (the one after).
3. Work on copies in a resource. Never change files of the game itself.

## Cut a door

1. The near model: `fivemforge asset script <model.ydr> <script.py>` changes it in Blender, or do it by hand with Sollumz. Cut the opening, close the edges.
2. The collision: take out the same piece in every `.ybn` that covers it. The names begin alike: `hi@...` for near, the plain one, `ma@...`. One forgotten file is an invisible wall.
3. The interior behind it: `fivemforge guide mlo`. Its portal sits exactly in the opening and looks outward.
4. The distant models may keep the painted door: nobody sees it from there.
5. The hiding shapes (occluders): one that fills the building makes the new room disappear. `fivemforge guide mlo-edit` has the way to change map files.

## Take the whole building away

| Part | What to do |
|---|---|
| near model and its props | remove the entity in a copy of its `.ymap`. The order of the others must not change, distant models point to it by number |
| distant models | the parent in the `_lod` map file and the piece in the block model of the quarter (`slod`): replace it with one without the building, or the old house stands there from 300 metres on |
| collision | cut it out of the `.ybn` of the quarter; the ground below often has a hole that needs a floor |
| lights at night | the distant lights are in separate `distantlights` and `lodlights` map files |
| occluders | remove the boxes of the building |
| reflections and shadows | models named `_reflproxy` and `_shadow` nearby |
| paths | peds and cars that drove around it: `fivemforge map routes` |

One big `.ymap` of the game belongs to one resource only: two resources that change the same one cancel each other. `fivemforge check <server>` names such pairs.

## Test

- Walk through the door, drive a car into it, shoot through it, look back out.
- From 100, 300 and 1,000 metres, by day and at night, and from a helicopter.
- With a second player inside and one outside.
- `fivemforge map check <resource>` before every upload, and `fivemforge map density <server>`: replaced quarters load many files at one place.

What this guide says about distant models and occluders is read out of the map files of the game; a building replaced from start to end was not tried here in the game.
