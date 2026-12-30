---
title: Weapons
summary: Add-on guns, melee and throwables from a vanilla one, own models, damage, recoil, attachments, retuning vanilla guns, limits and crashes
group: weapons
keywords: weapon, addon weapon, gun, pistol, rifle, knife, melee, grenade, throwable, recoil, damage, headshot, attachment, suppressor, scope, magazine, weapons.meta, weaponcomponents.meta, ox_inventory, invisible gun, WEAPONINFO_FILE, weapon crash
runs: yes
---
## Which way

| You want | Do |
|---|---|
| a new gun, blade or grenade | `weapon new WEAPON_VIPER --like carbinerifle --label "Viper" --model viper.glb` |
| the same with a finished .ydr and .ytd | `--model w_ar_viper.ydr` |
| only other numbers under a new name | the same without `--model`: it borrows the vanilla model |
| a vanilla gun with other numbers | `weapon patch WEAPON_PISTOL --set damage=20` |
| to repair or change a pack you have | `weapon check <resource>`, `weapon show <resource>`, `weapon tune <resource> --set ...` |
| many weapon resources, or a crash on Enhanced | `weapon merge <a> <b> --name weapons` |

`--like` decides everything the numbers do not: animations, holster, sounds, muzzle flash, ammo, slots in the weapon wheel. Choose the gun that is **held and reloaded** the same way, not the one that looks alike. Melee: `--like bat`, `knife`, `machete`; throwables: `--like grenade`, `molotov`, `smokegrenade`. `weapon list rifle` shows the candidates.

The numbers of all vanilla weapons are bundled. What you supply from your own game is only a vanilla *model* you want to edit: `fivemforge asset rpf`.

## What the files do

`weapon new` writes all of them; this is for reading packs from elsewhere.

| File | `data_file` | Without it |
|---|---|---|
| weapons.meta | `WEAPONINFO_FILE` | no weapon |
| weaponarchetypes.meta | `WEAPON_METADATA_FILE` | invisible gun |
| weaponanimations.meta | `WEAPON_ANIMATIONS_FILE` | held like nothing, no aiming; no `FirstPerson` sets: broken in first person |
| pedpersonality.meta | `PED_PERSONALITY_FILE` | carried like a pistol, no draw animation |
| weaponcomponents.meta | `WEAPONCOMPONENTSINFO_FILE` | no magazines or attachments |
| the name | `AddTextEntry` in a client script | the label reads NULL; `TEXTFILE_METAFILE` is refused by FiveM |

Loadouts, pickups and the shop file are for the story game; a server with an inventory needs none.

## The model

From glb, fbx, obj or blend the barrel must point somewhere: say it with `--forward` and `--up` if the picture shows it wrong. `--length` sets the size, `--offset` moves it in the hand, both in metres. **Look at the picture the command writes**: grip in the hand, muzzle at the end of the barrel.

A part that should move or come off is an object of its own in the file; the command lists what it recognised, for example a magazine.

## Damage

A player has 100 health to lose and up to 100 armour on top. `weapon show` calculates shots and seconds to kill at 5, 25, 50 and 100 m; compare your gun with a vanilla one before anyone tests it.

| Value | Balance it with |
|---|---|
| `damage` | `rpm`: seconds to kill is what players feel |
| `headshot` | 2 for most guns; above 4 every rifle is one tap |
| `falloff_start`, `falloff_end`, `falloff` | how a pistol stays a pistol |
| `spread` | lower is more exact |
| `clip`, `reload` | the pauses |

Melee is different: `Damage` is 0 in the file of every melee weapon of the game. The attack brings the number (`common/data/action/damages.meta`): 75 with any blade or club, 20 with fists and with the butt of a gun, 25 for a stomp. The weapon multiplies it: `--set melee=0.5` is `MeleeDamageMultiplier`, the stone hatchet has 3. The values are read from the game's files, the result is calculated and not tried in the game.

Two scripts must not both change damage: a `SetWeaponDamageModifier` in an old script multiplies what the file says.

## Recoil

The game has no climb: `RecoilShakeAmplitude` (`--set recoil=1.5`) only shakes the camera, and the bullets still land in the same circle (`spread`). What players call recoil is a script that lifts the view with every shot.

`weapon tune <resource> --climb 0.4` writes it: degrees per shot, 0.2 is mild, 0.6 strong, 0 removes it. For the guns of the game: `weapon patch guns --climb 0.4`, then `weapon patch snipers --climb 1.2` or a single weapon for other numbers. It runs only while one of these weapons is drawn. It is comfort, not protection: a cheater removes it like any client script, so never build balance on climb alone.

## Sound

- Guns: `fivemforge audio gun <resource> shot.wav`.
- Blades and clubs: the sound of a blow belongs to the attack too (`Sound` in `common/data/action/results.meta`, for example `MELEE_COMBAT_WOODEN_BAT`), and `Audio` in the weapon file is empty for all of them but the switchblade. An own one lies on top: `fivemforge audio sounds <folder> --out resources/mace_sounds`, then `fivemforge recipe hit-sound --into <resource>`. The server plays it for everyone near when `weaponDamageEvent` reports a hit.

## Handing it out

The server gives weapons, never the client. With an inventory the item is the weapon:

- **ox_inventory**: `--ox <folder>` writes the line into `data/weapons.lua`, `--icon viper.png` brings the picture to `web/images/WEAPON_VIPER.png`. `ensure ox_inventory` afterwards.
- **qb-core / qbx_core**: `fivemforge guide inventory` says where the item goes.

Without one:

```lua
-- server
local GUN <const> = `WEAPON_VIPER`

RegisterCommand('viper', function(player, args)
    local ped = GetPlayerPed(player)
    if ped == 0 then return end
    GiveWeaponToPed(ped, GUN, math.min(tonumber(args[1]) or 30, 250), false, true)
end, true) -- only for groups with the ace command.viper
```

Attachments: `GiveWeaponComponentToPed(ped, GUN, component)` on the server as well. A component works only when it is listed in the weapon's `AttachPoints`; `weapon part` does both.

## Limits and crashes

| Edition | Limit |
|---|---|
| Legacy | 512 weapon info files including the game's, 2048 components |
| Enhanced | reported: only 5 free components, crash at `GTA5_Enhanced.exe+0x188e395`; from about 11 separate weapon info files on, crash at `+0x1862b59`. `weapon merge` puts everything into one file |

- At most 7 attachment points with 12 components each.
- The `Name` at the end of weapons.meta must be unique across all resources, and so must weapon, slot and model names. `weapon check <resources folder>` compares all of them.
- Enhanced needs its own model files: `fivemforge asset convert <resource> --to enhanced`.
- After a change players must **join again**: weapon files are read at that moment, `ensure` is not enough.

## When it does not work

| You see | Reason |
|---|---|
| nothing in the hand | the name in GiveWeapon is not the `Name` in the file, or the model is missing: `weapon check` |
| gun invisible, shots work | no entry in weaponarchetypes.meta, or the .ydr has another name |
| gun sideways or in the wrist | wrong axes: build again with `--forward` and `--up` |
| flash or bullets from the wrong place | the muzzle bone; look at the marks in the picture |
| it kills with one shot | another damage script, or `headshot` |
| silent | the base weapon's sounds are used; own ones: `fivemforge audio gun <resource> shot.wav` |
| fine alone, broken with other packs | double names or a limit: `weapon check` on the whole resources folder |
| in a vehicle: one shot after reloading, then a pause, then the rest | `MakePedReload` does nothing there, and the game puts only one new round in until it is fired: `SetPedAmmo`, then `RefillAmmoInstantly(ped)` every frame until `GetAmmoInClip` is full, half a second at most |
| in a vehicle an empty gun jumps to the fists and back | the game takes it out of the hand at 0 rounds: keep one round in reserve while somebody sits, forbid the shot yourself, take it away again on foot |

No offline tool can prove how it feels: recoil, animation and sound in the hand are tested on a server.
