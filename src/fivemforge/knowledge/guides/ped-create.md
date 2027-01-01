---
title: Make a ped from an idea, image or mesh
summary: Compose a freemode outfit, fit a custom head or build a full body from a reference and inspect the result
group: people
keywords: ped from image, ped from glb, ped compose, ped head, custom character, drawing, prompt, turnaround, A pose, T pose, weights, face, freemode, outfit
---
For existing game files use `fivemforge guide peds`. To find a model already in the game try `fivemforge ped find cop`.

## A realistic person

Keep the freemode skeleton, face and articulated hands when the silhouette fits. Choose a game face close to the reference, then adjust the blend, features, hair and clothes. For a new cut model the garment over the body. For new paint on an existing shirt take the texture route instead.

```bash
fivemforge clothing body --ped male --out body.obj
fivemforge clothing model hoodie.glb --slot tops --ped male --out work
fivemforge clothing build work --out resources/street
fivemforge clothing check resources
```

For the paint route use `fivemforge clothing texture shirt.ydd --colour black --out work` before the build. See `fivemforge guide clothing` for matching arms to sleeves.

Start with this base-game `look.json`. An empty collection means the base game. Use a local index within that collection, even when the menu shows a different number.

```json
{
  "gender": "male",
  "packs": [],
  "components": [{"slot": "tops", "collection": "", "localIndex": 0, "texture": 0}],
  "hair": {"collection": "", "localIndex": 1, "color": 2},
  "skin": 2
}
```

To include add-ons list the pack folders in `packs`, relative to `look.json`. Use `fivemforge clothing id "m/jbib 450" --server server` to translate a menu number. Choose `props` by slot, collection, local index and texture too. Face choices go in `head`, `headBlend` and `faceFeatures`. A tattoo needs both a `collection` and an `overlay` in `tattoos`.

```bash
fivemforge ped compose look.json --out look
```

Open the preview and check the neckline, cuffs and waist. The static model shows the selected pieces and diffuse textures. Head blending, face sliders, skin and hair tints and tattoos need the game. Use the function returned by `apply.lua` on the local freemode ped.

Without installed game files, `fivemforge ped compose look.json --out look --payload-only` validates the description and writes `appearance.json` and `apply.lua`, skipping the picture and bake. It does not check custom pack contents. For a separate model, run `fivemforge ped compose look.json --out look --bake demo_actor` and check `look/demo_actor` with `fivemforge ped check look`.

## A custom head

Run `fivemforge ped head head.glb --ped male --out face` for a fitted mesh. For the same shape with different paint use `fivemforge ped head face.png --ped male --out face`. The PNG must follow the head UV layout. Project and paint a portrait onto that layout first, including the sides, ears and scalp.

Inspect the working files in `face/work` and the pack in `face/custom_head`. Run `fivemforge ped compose face/look.json --out look`. Inspect the neck seam, eyelids, lips and teeth. Try facial expressions in the game before claiming the head moves correctly.

## A full body

For a suit of armour or stylized figure, draw or model the same standing figure from front, left, back and right. Use a neutral A or T pose, open hands clear of the body, legs apart and equal height in each view. Include the soles and the top of the head when modelling. Reconstruct unseen details deliberately. A single picture leaves the back unknown.

**Optional local tools.** Run `comfy-forge status -Json` where installed. Check `lanes.image.ready` and `lanes.model3d.variants_ready` for `pixal3d-multi`. Skip image generation if you already have views. If either tool or its models are missing, use your own artwork or model over the body from `fivemforge clothing body --ped male --out body.obj` and continue with the GLB.

```bash
comfy-forge generate -Prompt "Turnaround of the same bronze armoured courier, full body A pose, four equal panels side by side, front, left, back, right, plain background" -Width 2048 -Height 512 -Out refs -Json
comfy-3d generate --variant pixal3d-multi --views front.png,left.png,back.png,right.png --name body --out mesh
```

Check the generated sheet for extra figures, swapped sides and inconsistent details. Correct it and split into one to four square pictures in the order shown for `--views`. With only the front, use `--views front.png`. For an intact four-view strip replace the entire views argument with `--image sheet.png`.

**Hair and brows.** Strands with alpha are for the component `hair`, and for `berd` when it is a long beard. In the head the game draws them as solid blocks: paint brows, stubble and a short beard into the texture of the face. From a model with strands, bake them in Blender: the face as the target, the strands as the source, colour mixed by their alpha. Lashes belong into `teef` or the head with `ped_hair_cutout_alpha`, never with `ped_hair_spiked`. `ped check` names a head with strands.

**Cloth that does not look like plastic.** A roughness map in the GLB becomes the shine; without one the item shines like a plain shirt. A normal map with folds and seams does more than any number. The shine map of the game (`--specular` of `clothing model`) holds red = how strong, green = how sharp, blue = which grain, alpha = how much of it. Typical red, green and blue of the game: shirt and trousers 22/30/58, suit 111/46/121, leather shoe 115/69/184, skin 110 to 165/40/230.

Inspect the returned mesh in a modeller. Reduce dense geometry, separate fused fingers and repair the face and UV seams. Keep enough loops at bending joints. Export the textured result as `body.glb`. Choose the matching skeleton and set `--pose a` or `--pose t` if automatic detection is wrong.

```bash
fivemforge ped from body.glb --name demo_actor --gender male --out resources/demo_actor
fivemforge ped check resources
fivemforge ped view demo_actor --server resources --out view.png
```

Inspect the picture and rotate the model in the editor, including above and below. Transferred weights can bend armour or pull fingers together. Correct the fit and weights where needed. A full mesh cannot be assumed to have game-quality finger or facial animation.

After loading the resource on a private development server and joining with a game client, use `fivemforge live ped demo_actor --out shot.png`. Walk, crouch, aim and turn the camera while watching the shoulders, wrists, hips and knees. A file check and a still picture cannot verify motion.
