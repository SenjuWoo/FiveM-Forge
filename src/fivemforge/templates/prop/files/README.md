# {{title}}

A model of your own as a prop.

1. `fivemforge map prop model.glb --name my_prop --out .` writes `stream/my_prop.ydr` and `stream/my_prop.ytyp` and adds the line for the ytyp to `fxmanifest.lua`.
2. Put the name into `MODEL` in `server/preview.lua`.
3. In `server.cfg`:

```cfg
ensure {{name}}
add_ace group.admin command.{{ident}} allow
```

`/{{ident}}` puts the prop in front of you, once more removes it. `/{{ident}} other_model` shows another one. A new or changed model needs a reconnect.

For a place on the map use the name in a `map.json`; in scripts use it like any other model.
