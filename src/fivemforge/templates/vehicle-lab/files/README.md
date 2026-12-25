# {{title}}

A test track for vehicles. Everything is behind one restricted command; results are printed in the F8 console.

```cfg
ensure {{name}}
add_ace group.admin command.{{ident}} allow
```

| Command | What it does |
|---|---|
| `/{{ident}} car <model> [type]` | puts you into a new vehicle; the type is `automobile` when left out, else `bike`, `boat`, `heli`, `plane`, `submarine`, `trailer` |
| `/{{ident}} accel` | times 0-50 up to 0-300, the 402 m and the top speed; the clock starts when the car moves |
| `/{{ident}} brake` | distance and time from 100 km/h to 0 |
| `/{{ident}} grip` | sideways grip in a steady circle |
| `/{{ident}} dump [word]` | handling values of this vehicle |
| `/{{ident}} set fBrakeForce 1.1` | changes a value at once; `*1.1` multiplies, `CCarHandlingData.fCamberFront -0.05` reaches sub handling |
| `/{{ident}} reset` | back to the values of the file |
| `/{{ident}} save` | prints the command that writes your changes into `handling.meta` |

For numbers you can compare: flat dry road, no traffic, the same frame rate, three runs, take the middle one. The same command again stops a measurement.

Changes are made on your own client only. Other players feel them once they are in `handling.meta`. Take this resource out before the server opens.
