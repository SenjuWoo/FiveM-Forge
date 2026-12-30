# Assets, clothing, weapons, animations

New

- `asset export` and `asset import`: a model out of any `.ydr`, `.ydd` or `.yft` as glb, blend, fbx or obj, and back. Only what was changed is new; shaders, bones, boxes, detail levels and flags stay as they were.
- `asset change`: bigger, to a size in metres, thicker, moved, turned, mirrored or without a part, without a 3D program. Collision and levels follow.
- `prop spin`, `open`, `animate`, `scroll`, `film`: fans that turn, lids and drawers that open, machines as they move in Blender, pictures that run. The answer shows eight moments of the movement.
- `draw sign`, `camo`, `wear`: signs, neon, posters, logos, graffiti and stencils out of words, as a picture or a finished prop; camouflage without a seam; pictures made old.
- Guide `moving-props`; plan routes for all of it in English, German and Spanish.

Repaired

- `clothing model`: arms, gloves and sleeves were scaled to the wrong length; they are now measured from fingertip to fingertip, and what is already in place stays. Hats sit on the head and not over the eyes. A mesh without normals is smooth.
- `tattoo draw` shows the design on the real body of the installed game.
- `weapon new` puts the muzzle and the suppressor on the end of the barrel, in the file and in the check picture. Weapons with a palette show their colour in `asset view`.
- `anim info` no longer calls the clip of a prop an emote. `anim convert` sends a file without a skeleton to `prop animate`.
- `map prop` says when it leaves out an animation.
