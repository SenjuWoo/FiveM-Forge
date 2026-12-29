---
title: CfxLua vectors: vector, vec, vector2/3/4 and tables across borders
summary: vector()/vec() take 1-4 args, vector2/3/4 are first-class types, no vector1, swizzles, length/norm, distance, table boundaries
group: code
keywords: vector, vectors, vector2, vector3, vector4, vec, vec2, vec3, vec4, vector1, swizzle, swizzles, xy, xyz, norm, heading, w, table.unpack, json, nui, sql, cfxlua, lua
runs: yes
---
CfxLua vectors are first-class values, not Lua tables. Construct them with `vector2/3/4` or the short `vec2/3/4` forms. `vector(...)` and `vec(...)` dispatch on the number of arguments: **1 -> number, 2 -> vector2, 3 -> vector3, 4 -> vector4**. There is no separate `vector1` type: `vector(1) == 1`.

```lua
-- shared
local a = vector2(10.0, 20.0)               -- XY
local b = vector3(10.0, 20.0, 30.0)         -- world XYZ
local c = vector4(10.0, 20.0, 30.0, 90.0)  -- XYZ + w
print(vector(1) == 1, type(vector(1)))     -- true, number (no vector1)
print(type(vector(1, 2)), type(vector(1, 2, 3)), type(vector(1, 2, 3, 4)))
print(type(vec(1, 2, 3)), type(vec4(1, 2, 3, 4)))
```

## What a vector has

- `vector2` is `x, y`; `vector3` is `x, y, z`; `vector4` is `x, y, z, w`. `w` is commonly used as a heading in this ecosystem and in spawn recipes, but that is a convention, not an engine guarantee; read each native's signature.
- Read `.x`, `.y`, `.z`, `.w` and swizzles such as `.xy`, `.xyz`, `.xyz` on a `vector4`. Vectors are immutable: do not assign `v.x = 1`; build a new vector.
- Componentwise `+`, `-`, `*`, `/`, unary `-`, equality, `#v` (length/magnitude), `norm(v)` (the same length), and `table.unpack(v)` work. Distance is `#(a - b)` for the same dimensionality, or `#(a.xy - b.xy)` to ignore height.
- Plain tables are **not** vectors: they have no vector arithmetic, and `#table` is the table length (usually 0), not a distance.

```lua
-- shared
local shop = vec3(25.7, -1347.3, 29.5)
local at = shop + vec3(3.0, 0.0, 0.0)
print(#(shop - at), #vector2(3.0, 4.0), norm(vector2(3.0, 4.0)))
local xy = at.xy                         -- vector2
local x, y, z = table.unpack(shop)       -- components as numbers
print(type(xy), x, y, z)
```

## Natives and boundaries

Many natives return or accept vectors directly; others take separate `x, y, z` or `x, y, z, heading` arguments. Check `fivemforge native <name>` and match the signature; do not assume a `vector4` can be passed where four numbers are required (or the reverse).

Events, exports, JSON, SQL and NUI copy plain data: convert vectors explicitly at the border and rebuild/validate the numbers on the other side. Do not send a vector object and hope the network or JSON keeps its type.

```lua
-- shared
local pos = vector4(215.0, -810.0, 30.5, 180.0)
-- send a plain table: { x, y, z, w }; validate numbers after decode or NUI input
local packed = { x = pos.x, y = pos.y, z = pos.z, w = pos.w }
local decoded = json.decode(json.encode(packed))
local function num(value) return type(value) == 'number' and value == value and value or nil end
local back = vector4(num(decoded.x) or 0.0, num(decoded.y) or 0.0, num(decoded.z) or 0.0, num(decoded.w) or 0.0)
print(type(back), back.xyz == pos.xyz)
```

For a boundary protocol that must carry the type tag, a plain `{ __vec = n, x = ..., y = ..., z = ..., w = ... }` table is also fine; the receiving side must still rebuild with `vector2/3/4` and validate every number. `fivemforge guide lua` covers the rest of CfxLua.
