# {{title}}

Shops that sell items, buy items, or both. A clerk stands at every shop. The server checks the place, the job, the price, the stock and the room in the inventory, and gives the money back when an item cannot be handed over.

## Needs

- A FiveM server with OneSync
- ox_lib
--@if framework=auto
- One of qbx_core, ox_core, es_extended or qb-core with qb-inventory. The script finds the running one at its own start.
--@end
--@if framework=esx
- es_extended
--@end
--@if framework=qbcore
- qb-core and qb-inventory
--@end
--@if framework=qbox
- qbx_core and ox_inventory
--@end
--@if framework=ox
- ox_core and ox_inventory
--@end
--@if framework=own
- `{{core}}`, the core of this server made with `fivemforge new framework`, and ox_inventory with the bridge of that core. For another core change the calls in `server/framework/own.lua`
--@end

ox_target is used when it starts before this resource; without it players press a key.

## Install

1. Copy the folder `{{name}}` into `resources`.
2. Put your shops into `config/shared.lua`. Every item must exist in your inventory.
3. Add `ensure {{name}}` to `server.cfg`, after the resources named above.

## A shop

```lua
general = {
    label = '24/7',
    ped = 'mp_m_shopkeep_01',
    blip = { sprite = 52, colour = 2, scale = 0.7 }, -- leave it out for a hidden shop
    jobs = { police = 2 },                           -- leave it out for everybody; else job and lowest grade
    locations = { vector4(24.47, -1346.62, 29.5, 271.66) },
    sells = { { name = 'bandage', label = 'Bandage', price = 40, stock = 10 } },
    buys = { { name = 'phone', label = 'Phone', price = 120 } },
}
```

`stock` is optional. The shops are filled up every `Config.RestockMinutes` (`config/server.lua`).

Texts are in `locales/`. The language is the one of ox_lib: `setr ox:locale de` in `server.cfg`.

## For other scripts (server)

```lua
AddEventHandler('{{name}}:bought', function(src, shopId, item, count, price) end)
AddEventHandler('{{name}}:sold', function(src, shopId, item, count, price) end)
```
