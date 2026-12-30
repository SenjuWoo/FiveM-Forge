---
title: Who uses this, and what breaks when I change it
summary: Every place that fires, handles or calls an event, export, callback, command or page message, across all resources of a server
group: code
keywords: context, callers, providers, references, who calls, where is it used, change impact, rename an event, delete an export, exports, events, NUI
---
## Ask before you rename or delete

```text
fivemforge context <server folder> shop:buy --exact       one name: who handles it, who sends it
fivemforge context <server folder> my_shop                one resource: all its ways in and out, and who uses them
fivemforge context . --resource my_shop --kind callback   only this resource, only one kind
```

Always give the folder of the whole server: with one resource alone, callers in others stay unseen. `--kind` is `event`, `callback`, `export`, `nui`, `command` or `dependency`.

## Read the answer

| Field | Meaning |
|---|---|
| `matches.items` | one row per place: `role` `define` is the place that answers, `call` the place that asks; `at` is file and line |
| `counts` | how many of each kind, also those not shown; `matches.next` is the command for the rest |
| `related` | resources that are touched as well |
| `ambiguous` | several resources offer the same name with `provide`: only one of them can run |
| `skipped` | places that could not be read. **Not zero: an empty list proves nothing** |

Then open each place, change both ends, and run `fivemforge check` and `fivemforge test` on every resource you touched.

## What it cannot see

It reads names that stand in the code as text. It follows a local name for a known function (`local register = lib.callback.register`) and files imported with `@resource/file`. It does not see:

- names put together while running: `TriggerEvent('shop:' .. action)`. Search for the first half as text;
- encrypted resources, C#, scripts inside an HTML file, files above 2 MiB;
- wrappers it does not know: your own `Notify(...)` that fires an event for others. Ask for the event and for the wrapper.

A part of a name finds more than the whole: `fivemforge context . shop`. Large and small letters do not matter; `--exact` takes the name as it is written, also when a resource has the same one.

## Messages of a page

`fetch('https://my_shop/buy')`, `$.post` and small helpers around them are recognised as calls of `RegisterNUICallback('buy')`, also with `GetParentResourceName()` and a template string. Keep the helper and its calls in one file. A route that is worked out while running, or a helper imported from another file, has to be looked up by hand.
