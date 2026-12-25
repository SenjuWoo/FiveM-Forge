# {{title}}

A company around the job `{{job}}`: employees start and stop work, write invoices and get a commission; the boss runs the staff and the company account.

## Needs

- A FiveM server with OneSync
- ox_lib and oxmysql. The table `{{ident}}_accounts` is created at the first start.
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
- `{{core}}`, the core of this server made with `fivemforge new framework`. For another core change the calls in `server/framework/own.lua`
--@end
- The job `{{job}}` in your framework. Its highest grade must be marked as boss: `isboss` on QBCore and Qbox, the grade name `boss` on ESX, the account role `owner` on ox_core.

ox_target is used when it starts before this resource; without it players press a key.

## Install

1. Copy the folder `{{name}}` into `resources`.
2. Set the job, the places and the blip in `config/shared.lua`; commission and limits are in `config/server.lua`.
3. Add `ensure {{name}}` to `server.cfg`, after the resources named above.

## How it is used

| Who | What | How |
| --- | --- | --- |
| Employee | start and stop work | at the duty point |
| Employee on duty | bill somebody nearby | `/{{ident}}_invoice` |
| Boss | account, staff, grades, hire, fire | at the desk |

A boss manages everybody with a lower grade, also people who are offline. Customers and new employees have to accept.

Texts are in `locales/`. The language is the one of ox_lib: `setr ox:locale de` in `server.cfg`.

## For other scripts (server)

```lua
exports['{{name}}']:getBalance()
exports['{{name}}']:addMoney(500)  -- true when it worked
exports['{{name}}']:takeMoney(500) -- false when the company does not have that much

AddEventHandler('{{name}}:invoicePaid', function(src, customer, amount, reason) end)
AddEventHandler('{{name}}:transferred', function(src, direction, amount) end)
```
