---
title: Tuning parts and workshops
summary: Spoilers, bumpers, skirts, bonnets and roll cages for the real tuning menu of a car; which slot, bone and collision; a workshop script with neon, tint, stance, wheels, extras and engine; the natives behind each
group: vehicles
keywords: number plate, license plate, plate texture, turret, vehicle weapons, armed car, tuning parts, mod kit, carcols, spoiler, body kit, bumper, side skirts, splitter, wing, roll cage, roof rack, los santos customs, mechanic, workshop, neon, underglow, window tint, stance, camber, xenon, plate style, SetVehicleMod, modkit
---
```bash
fivemforge vehicle part resources/viper ducktail.glb --slot spoiler --label "Ducktail" --picture part.png
fivemforge vehicle part resources/viper --generate wing,lip,race_wing
fivemforge vehicle kit resources/viper
fivemforge new mechanic workshop --set framework=qbox
```

A tuning part is a small model of its own. The kit of the car says in which menu it stands, on which part of the car it hangs and which old part it hides. `vehicle part` writes all of it: model with collision and three detail levels, the entry in `carcols.meta`, the kit in `carvariations.meta`, the name in the menu.

## Parts

- **Slot**: the menu. `spoiler bumper_f bumper_r skirts exhaust rollcage grille bonnet roof ...`: `fivemforge data vehicle-slots`. Several models in one call are several choices of that menu.
- **Drawn by the forge** (`--generate`): `lip wing race_wing splitter skirts rollcage roofrack`, measured on this car, in its paint.
- **Where it sits**: a model made on the car keeps its place. One made at the origin goes where such parts sit; `--at 0,-2.1,0.7` puts its middle somewhere else.
- **Bone**: a spoiler hangs on the boot and opens with it. Another one: `--bone chassis`.
- **What it hides**: a new bumper hides the old one when it is about as large. By hand `--off bumper_f`, nothing `--off none`.
- **Out again**: `fivemforge vehicle kit resources/viper --remove viper_spoiler_1`; the last change back: `fivemforge vehicle edit resources/viper --undo`.

A car of the game under a new name keeps the parts of the game beside the new ones when the forge finds its kit in the installed game. A car without a kit of its own gets one with the usual engine, brake, gearbox, suspension and armour levels.

The collision of a tuning part only works for shots and touches while it is fitted; the car keeps its own for crashes.

## Workshop

`fivemforge new mechanic workshop` is a finished script: the driver tries parts, paint, neon, tint, plates, rims, extras, liveries, stance and engine levels on the car, pays, and the work is kept under the number plate. Places, prices, jobs and choices are in `config/shared.lua`.

Prices, owner and place are checked on the server. Only what the game has to do on the client happens there, because these natives exist on clients only:

| What | Natives, on the client that drives |
|---|---|
| parts | `SetVehicleModKit(vehicle, 0)` once, then `SetVehicleMod(vehicle, type, n, false)`; -1 is the original |
| how many | `GetNumVehicleMods(vehicle, type)`; the name: `GetLabelText(GetModTextLabel(vehicle, type, n))` |
| turbo, xenon | `ToggleVehicleMod(vehicle, 18, true)`, `ToggleVehicleMod(vehicle, 22, true)` and `SetVehicleXenonLightsColor(vehicle, 1)` |
| neon | `SetVehicleNeonLightEnabled(vehicle, 0..3, true)` for left, right, front, back; `SetVehicleNeonLightsColour(vehicle, r, g, b)` |
| window tint | `SetVehicleWindowTint(vehicle, 1)`; the model needs `window_` parts. `fivemforge data window-tints` |
| plate style | `SetVehicleNumberPlateTextIndex(vehicle, 1)`: `fivemforge data plates` |
| rims | `SetVehicleWheelType(vehicle, 5)` first, then mod 23; on bikes 24 as well |
| extras | `SetVehicleExtra(vehicle, 3, false)` shows it, `true` takes it off. Setting one can repair the bodywork |
| livery | `SetVehicleLivery(vehicle, n)` for pictures in the model, mod 48 for wraps in the kit |

The game sends these to other players by itself. It does not send the stance.

## Stance

`SetVehicleWheelXOffset` and `SetVehicleWheelYRotation` are forgotten in every frame, and no other player sees them. So: the server writes the values on the vehicle (`Entity(vehicle).state:set(...)`), and every client sets them for the vehicles near it, in a loop that sleeps when there are none. `client/stance.lua` of the workshop does this. `SetVehicleSuspensionHeight(vehicle, 0.03)` lowers the body by 3 cm for the eye; it does not change how the car drives.

## Number plates

The text belongs to the vehicle (`SetVehicleNumberPlateText`, 8 characters), the look to one of 13 styles (`fivemforge data plates`). A plate of your own takes the place of a style: FiveM has no way yet to add one. The pictures lie in the dictionary `vehshare` of the game as `plate01` to `plate05` and `yankton_plate`, each with a relief `plate01_n`; the letters are `vehicle_generic_plate_font`.

1. Draw the plate empty, 512 x 256, no letters. `fivemforge texture make plate_a.png --out stream/abc_plates.ytd` makes the file.
2. Put it in place of a picture of the game with the script in `fivemforge guide textures#replace-a-texture-of-the-game`: `FROM = { 'vehshare', 'plate01' }`, `WITH = { 'abc_plates', 'plate_a' }`.
3. The colour and the place of the letters stay those of the style: choose a style whose letters fit. Reported: `plate01` is style 0 and so on, `yankton_plate` style 5; look at it in the game.

Every car with this style shows the new plate, traffic too.

## Weapons and turrets

A car fires through weapons in `handling.meta` and through bones such as `turret_1base` and `weapon_1a` in the model. The forge does not build turrets into a mesh. Two ways that work with it: a copy of an armed vehicle (`fivemforge vehicle new mytank rhino`, then its handling, paint and price), or a script that decides who may drive one. A single gun is switched off with `DisableVehicleWeapon(true, weapon, vehicle, ped)`.

## When a part does not show

| What people see | Cause |
|---|---|
| the menu is empty | no `SetVehicleModKit(vehicle, 0)`, or `carvariations.meta` names another kit: `fivemforge vehicle check` |
| parts of another car | two cars with the same kit id: `fivemforge vehicle ids resources --apply` |
| the part is there but invisible | its file is not in the resource, or belongs to the other edition |
| floats behind the car | it was made around the origin and hangs on a bone: `vehicle part ... --at` |
| shows as a word such as VIPERSPOILER1 | the text is missing: `AddTextEntry` in `client/names.lua` |
| old and new bumper together | `--off bumper_f` |

Delete spawned cars of it before the resource restarts, then spawn a new one.
