---
title: Handling
summary: Tune a car in the right order, with targets instead of guesses: speed, 0-100, grip, drift, brakes, suspension, flags; measure it, keep it, sync it
group: vehicles
keywords: handling.meta, drift, grip, top speed, acceleration, traction, suspension, brakes, drive bias, rwd, awd, wheelie, rollover, SetVehicleHandlingFloat, handling editor, sub handling, bike, boat, plane, helicopter
runs: yes
---
```bash
fivemforge vehicle handling sultan                      # every value, with the middle of its class
fivemforge vehicle handling sultan suspension           # what the fields about it mean
fivemforge vehicle handling resources/viper --want "more grip, a bit less top speed, better brakes"
fivemforge vehicle handling resources/viper --style drift
fivemforge vehicle handling resources/viper --top-speed 260 --zero-to-100 4.5 --drive rwd
fivemforge vehicle handling resources/viper --set fBrakeForce=*1.2 --set vecCentreOfMassOffset.z=-0.1
```

Every change shows before and after, the predicted top speed and 0-100, and warns when values break the car. `--live` prints the change as client Lua instead of writing it. A game car is never changed in place: `--out resources/sultan_handling` writes a resource that replaces its values.

## In your own words

`--want` takes wishes the way a driver says them, in English, German or Spanish: `"too slow and it understeers"`, `"mehr Grip, weniger Höchstgeschwindigkeit"`, `"brakes 20% stronger"`, `"260 km/h, 0-100 in 4 s"`. "A bit" is half a step, "a lot" two. The answer shows what it understood, every value before and after, and the predicted speed. What it does not understand it says, and changes nothing.

## What decides what

| Question | Fields | Know this |
|---|---|---|
| Top speed | `fInitialDriveForce` against `fInitialDragCoeff`, limited by 1.2 x `fInitialDriveMaxFlatVel` | `fInitialDriveMaxFlatVel` is the length of the gears, not the top speed. Alone it changes little |
| 0-100 | force, then grip on the driven wheels, then shift time | past the grip limit more force only spins the wheels |
| Mass | `fMass` | changes collisions, not acceleration: forces are per kilogram |
| Drive | `fDriveBiasFront` | 0 rear, 1 front, 0.1 to 0.9 all four. 0.05 counts as 0 |
| Grip in corners | `fTractionCurveMax`, `fTractionCurveMin` | in g. Min at 85 to 98 % of max: below that it lets go suddenly, above max it grips while sliding |
| Under- and oversteer | `fTractionBiasFront` | below 0.5 the rear holds better; steps of 0.005 |
| Launch | `fLowSpeedTractionLossMult` | 0 no wheelspin, 1.5 a lot |
| Rolling over | z of `vecCentreOfMassOffset`, `fAntiRollBarForce`, `fRollCentreHeight*` | lower the centre a little, not below -0.2 on a car |
| Brakes | `fBrakeForce`, `fBrakeBiasFront` | 0.8 to 1.1 for a sports car; bias near 0.5 to 0.65 |
| Ride | `fSuspensionForce`, limits, `fSuspensionRaise` | raise above 0.05 lifts the body off its wheels |

## Order

Change one group, test, go on. A later group never repairs an earlier one.

1. Start from a car of the same class and drive: `fivemforge data vehicles sport` lists them.
2. Mass, centre of mass, drive.
3. Speed and 0-100 with the two targets. They set force, drag and gear length together.
4. Brakes, measured against the car you started from.
5. Grip, then its balance front to rear.
6. Suspension and anti-roll bars.
7. Flags last: `--flag NAME`, `--flag no-NAME`. All flags with their effect: `fivemforge data handling-flags`.

## Styles

`realistic arcade grip race drag offroad heavy drift`. A style only moves values that are outside its range, so a tuned car keeps its character; it does not change the model of the car or the class it races in.

Drift uses the values of the game's own drift cars: much force and much drag, so the throttle answers at once and the top speed stays low, a steering angle of 76 degrees, equal grip in the curve and while sliding. Lowering `fTractionLossMult` alone makes ice, not a drift car.

After a style set the targets again if the speed matters: `--style race --top-speed 280`.

## Measure it

```bash
fivemforge new vehicle-lab lab
```

In the game: `/lab car viper`, then `/lab accel`, `/lab brake`, `/lab grip` on a flat dry road, three runs each. `/lab set fBrakeForce 1.1` changes the car at once, `/lab save` prints the command that writes the changes into the file. With a running test server `fivemforge live handling fBrakeForce=1.1` does the same from here.

The forecast of the forge uses the game's own formula for the top speed; 0-100 is a simulation, good to compare two versions, a few tenths off in the game. A computer with more frames per second drives faster: on Legacy the same car reached 185 km/h at 30 and 227 km/h at 350 frames per second in one measurement (reported in the source of FiveM, 2026-12).

## In scripts

Runtime handling belongs to one vehicle on one client. Others do not get it: put the wanted values into a state bag of the vehicle and let every client apply them.

```lua
-- client
AddStateBagChangeHandler('handling', '', function(bag, _, values)
    local vehicle, stop = GetEntityFromStateBagName(bag), GetGameTimer() + 5000
    while vehicle == 0 and GetGameTimer() < stop do -- the value can come before the vehicle
        Wait(50)
        vehicle = GetEntityFromStateBagName(bag)
    end
    if vehicle == 0 or not values then return end
    for field, value in pairs(values) do SetVehicleHandlingFloat(vehicle, 'CHandlingData', field, value + 0.0) end
    ModifyVehicleTopSpeed(vehicle, 0.0) -- once, after the last field: without it the engine keeps the old values
end)
```

Set the state on the server, from a list the server owns: `Entity(vehicle).state:set('handling', { fInitialDriveForce = 0.34 }, true)`. A client that may send its own values drives 900 km/h.

`ModifyVehicleTopSpeed` sets the transmission up again, and its number is per cent on top of the top speed. The forge writes 0.0 everywhere: new values, nothing on top. That follows from the native's documentation and was not seen in the game; many scripts use 1.0, which adds one per cent with every call. If a change of `fInitialDriveForce` does nothing in your test, try 1.0.

Sub handling works the same way with its class, for example `'CCarHandlingData', 'fCamberFront'`, when the vehicle has it. `fivemforge recipe handling-mode` is all of this, tested: modes from a list of the server, every class and kind of field, and the old values back when the driver gets out.

## Other vehicles

| Kind | Needs | Speed comes from |
|---|---|---|
| motorcycle, bicycle | `CBikeHandlingData` | force and drag as on a car; `fMaxBankAngle` 36 to 43 |
| boat | `CBoatHandlingData` | `fInitialDriveForce`; the forge does not predict it |
| plane, helicopter | `CFlyingHandlingData` | `fThrust`, not the engine |
| trailer | `CTrailerHandlingData` | nothing |

Without its sub handling such a vehicle does not work, so copy the whole entry: `fivemforge vehicle handling frogger --out resources/myheli`. `fivemforge vehicle handling frogger CFlyingHandlingData` explains its fields.

## When a change does nothing

- The car was spawned before the change. Spawn it again.
- Another resource has an entry with the same `handlingName`: `fivemforge vehicle check resources` names both.
- A tuning script or a drift mode sets runtime handling: search the resources for `SetVehicleHandling`.
- The value is written wrong: fields the game does not know are ignored without a message. `check` finds them.
