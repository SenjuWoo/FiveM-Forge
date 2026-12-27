---
title: Clothing: packs, models, recolours, limits
summary: Add-on and replacement clothing from model to resource, how the game finds an item, clothing.json, limits, and why something is invisible, naked or wrong
group: people
keywords: clothing, clothes, eup, ydd, ytd, ymt, addon clothing, clothing pack, drawable, component, prop, hat, shoes, heels, jbib, uppr, lowr, freemode, mp_m_freemode_01, mp_f_freemode_01, invisible clothes, texture variation, collection, shop meta, creature metadata, retexture, logo, merge clothing, 128 limit, outfit pack
---
```bash
fivemforge clothing body --ped male --out body.obj                            # joints, measures and the bare body to model on
fivemforge clothing texture shirt.ydd --colour black,#a01c20 --out work      # recolour; --logo crew.png --at back; --template uv.png to paint on
fivemforge clothing model hoodie.glb --slot tops --ped male --out work        # mesh -> .ydd with skeleton weights, LODs, textures
fivemforge clothing build work --out resources/street                         # loose files -> add-on resource
fivemforge clothing view resources/street --item street_m/jbib_000            # look at it before anybody joins
fivemforge clothing check resources                                           # also finds packs that collide with each other
fivemforge clothing catalog server --ped male --slot jbib --range 0-23 --out tops.png  # numbered sheet of global IDs
fivemforge clothing id "m/jbib 450" --server server                           # number in a menu <-> collection and number in its pack
```

Tested here: files are written, read back, compared with the game's own and rendered. Not tested: how it moves in the game.

The number that menus and saved outfits use counts through all packs in the order the server starts them. `clothing catalog <server>` and `clothing id --server` work that order out from server.cfg; a pack that is not started has no numbers. Adding a pack in front of others moves theirs.

To wear these pieces together or bake a separate ped, see `fivemforge guide peds#from-an-idea-or-an-image` and `fivemforge guide ped-create` for `ped compose`.

## Slots

| Id | Name | What | Id | Name | What |
|---|---|---|---|---|---|
| 1 | berd | masks | 8 | accs | undershirts |
| 2 | hair | hair | 9 | task | vests, armour |
| 3 | uppr | arms, bare torso, gloves | 10 | decl | decals on tops |
| 4 | lowr | trousers | 11 | jbib | tops, jackets |
| 5 | hand | bags, parachutes | 0 | p_head | hats, helmets (prop) |
| 6 | feet | shoes | 1, 2 | p_eyes, p_ears | glasses, ear pieces (props) |
| 7 | teef | chains, ties, scarves | 6, 7 | p_lwrist, p_rwrist | watches, bracelets (props) |

A top covers the torso but not the arms: every jacket needs the matching `uppr` (short sleeves, long sleeves, gloves). Arms sticking through a sleeve, or no arms at all, are this and not a broken model. "No undershirt" is `accs` 15 for the male ped and 14 for the female one.

| `uppr` of the base game for | Male | Female |
|---|---|---|
| long sleeves | 4, 1, 12, 14, 6 | 3, 1, 5, 6 |
| short sleeves | 0, 11, 8 | 14, 2, 0 |
| no sleeves | 2, 5 | 4, 11, 12 |
| nothing worn | 15 | 15 |

Measured from the game's files, least skin first. `clothing view` and `model` draw the item on the body of the installed game (after `fivemforge vanilla index`) with the first of these, and `skin_through` counts skin that stands out of the cloth. A plain dummy shows less.

## How the game finds an item

`mp_m_freemode_01_<collection>^jbib_003_u.ydd` with `mp_m_freemode_01_<collection>^jbib_diff_003_a_uni.ytd`. `_u` with `uni` for cloth only, `_r` with `whi` when skin is visible in the model; textures count a, b, c without gaps. Props use the ped folder `mp_m_freemode_01_p_<collection>` and no suffix.

The `.ymt` of the collection says how many drawables and textures exist, a `SHOP_PED_APPAREL_META_FILE` in the manifest makes the game load it. `clothing build` writes all of it and compares both sides. Never edit these by hand; put wishes into `clothing.json` and build again: items keep their places.

## options

`clothing.json` beside the files. Paths are relative to it, everything is optional:

```json
{
  "name": "street",
  "items": {
    "male/tops/hoodie.ydd": {"textures": ["hoodie_black.png", "hoodie_red.png"], "first_person": "hoodie_fp.ydd"},
    "female/shoes/pumps.ydd": {"heels": 1.0, "sound": "shoe_high_heels"},
    "male/hats/beanie.ydd": {"cut_hair": 0.6},
    "male/masks/old.ydd": {"skip": true}
  }
}
```

| Key | Meaning |
|---|---|
| `slot`, `ped` | when folder and file name do not say it |
| `textures` | files in the order a, b, c |
| `skin` | true: parts of the model show the player's skin (`_r`) |
| `heels` | shoes: lifts the ped and tilts the feet; needs a model made for it |
| `cut_hair` | hats: presses hair down, 0 to 1. The hair must have the shape for it, the game's own has |
| `sound` | a sound name of the game, for example `shoe_heavy_boots`, `cloth_upper_jacket_leather` |
| `first_person` | second model, shown to the wearer in first person |
| `alternates`, `switch` | `{"1": "tucked.ydd"}` and `{"1": ["male/trousers/baggy.ydd"]}`: with those trousers on, show the tucked shirt |
| `cloth` | the `.yld` of a cloth simulation |
| `hide_in_first_person`, `flags` | draw flags |

## Numbers move, names do not

`SetPedComponentVariation(ped, 11, 632, 0, 0)` counts through all collections: the game's, its updates, then the packs in start order. A game update or one more pack, and 632 is another shirt. Store collection and local index: `SetPedCollectionComponentVariation(ped, 11, 'street_m', 3, 0, 0)`. `fivemforge clothing id m/jbib 312` translates the game's own numbers. What is saved already: `fivemforge guide ped-appearance migrate`.

## Limits

| What | Limit |
|---|---|
| drawables per slot in one collection | 255; before July 2026 it was 128, so clients on old versions lose the ones above |
| props per collection | 255 over all anchors |
| textures per drawable | 26 (a to z) |
| collections per ped | Legacy: about 159 more than the game's own (inferred; needs a client from the end of 2026). Enhanced: about 256 with the game's own, and joining crashes were reported with two or more packs (issue 4468, open) |
| texture size | 512 is what 99 of 100 textures of the game have; 1024 for large prints. 2048 costs 16 times the memory, for every variant somebody wears |
| triangles | 99 of 100 tops of the game stay below 6,000, trousers below 3,600, shoes below 5,200; `clothing check` compares |

`build` and `merge` split at these limits themselves. Many small packs cost start time and collections: `fivemforge clothing merge packs/a packs/b --out resources/clothes` makes few of them and writes the table old place to new place.

## Something is wrong

| Symptom | Cause |
|---|---|
| all add-on clothes invisible or missing for everybody, no error, fine with friends | server with more than 10 slots and a key without a paid plan: `^` files need the policy `subdir_file_mapping` |
| item invisible | texture file missing or named wrong, or `_u`/`_r` differs between model, texture and `.ymt`: `clothing check` |
| clothes of another pack appear | two resources use the same collection name; the one loaded last wins |
| right on the hanger, wrong on people after an update | saved global numbers, see above |
| stretched to the ground or to the middle of the map | weights to bones the ped does not have, or none: `clothing model` with `--weights-from <similar.ydd>` |
| skin colour of legs or hands differs | an `_r` texture larger than 512, or `skin` missing |
| blurry until close, or textures disappear in crowds | too much texture memory: `fivemforge asset optimize <resource>`, fewer 2048 |
| `Pool Full, Size == 60` with `0x86CA0EE2` | ClothStore: more than about eight `.yld`; it cannot be raised |
| changed pack, players see the old one | clothing loads when a player joins: they must reconnect |

## Replacing instead of adding

`fivemforge clothing replace my.ydd --as "m/jbib 312" --out resources/new_shirt` shows your model wherever the game's own item is worn. No metadata, works on every plan because it is one file per item, but the original is gone for everybody, and the texture count stays that of the original.

## Enhanced

The same files, converted: `clothing build --edition both` writes `stream/` and `stream_enhanced/`. The base game has more collections there, so global numbers differ between the editions; names do not. With many packs add `increase_pool_size "MetaDataStore" 100` to `server.cfg`.

Leave hats (`p_head`) out of the Enhanced version for now: the game itself fills that slot (255 hats for men, 254 for women), and one report says that two add-on hats broke nearly all the others (December 2026, not tried here). `check --edition enhanced` names them.
