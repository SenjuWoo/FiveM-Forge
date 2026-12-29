---
title: Checking, repairing and trying out a script
summary: What a finding says, one repair at a time with a way back, everything used once by a player and a cheater, and what none of it can show
group: code
keywords: check, findings, --next, --apply, --undo, --run, --drive, repair, autofix, choose, undo, false alarm, drive, try out, hostile values, safe edit
---
`check` reads a resource, `check --run` also uses it, `check --apply` repairs it. None of them needs the game.

## The loop

```
fivemforge check <resource> --next          the one thing to repair now, with the code around it
fivemforge check <resource> --apply <id>    puts its edit into the file, checks again, takes it back when it breaks something
fivemforge check <resource> --run           when nothing is left: uses everything once and says what went wrong
```

Run what `next` names until the answer has `"done": true`. `check <resource> --apply` without an id makes all safe edits at once; `--dry` shows them and writes nothing. `check <resource> --undo` brings the files back as they were before the last repair, once more for the one before.

## What a finding says

| Field | Means |
|---|---|
| `id` | its name for `--apply`; it stays the same while lines move |
| `why` | `stops`: it does not work. `exploit`: a cheater gains from it. `breaks`: it goes wrong now and then. `slow`, `tidy` |
| `sure` | `seen`: it happened in a run. `high`: read from the code. `medium`: read from the code by a rule that is wrong now and then, or seen with a guessed value |
| `edit`, `safe` | the exact change; `safe` means that nothing changes for an honest player |
| `choose` | nobody can know it for you, like how many at once or how often: pick with `--apply <id>:2` |
| `ran` | the call that made it happen, and what came of it |
| `also` | more lines with the same mistake |

A finding can be wrong. When the code is right as it is, write `-- forge: ignore RULE` (`// forge: ignore RULE` in JavaScript) on the line above it, with the reason. `fivemforge check --explain <RULE>` says what a rule means.

## Everything used once

`fivemforge boot <resource> --drive` starts the resource with its framework and two players. One plays: events, callbacks, commands, keys, menus, dialogs, target options, places and messages of the page, with the values the script itself uses. One cheats: nothing at all, an empty table, a table without its fields, the same entry twice, an empty text, a text with SQL in it, `false`, a negative number, half a number, NaN, infinity and huge numbers, three times in a row, from far away. Then the resource stops and starts again with both in the game.

| Seen | Means |
|---|---|
| `RUN-ERROR`, `RUN-SQL` | a script error, a query the database refuses |
| `RUN-MONEY`, `RUN-FREE`, `RUN-THEIRS`, `RUN-BROKE` | a made-up value pays more, anybody is paid as often as he likes, another player is robbed, a balance is below zero or no number |
| `RUN-ENDLESS`, `RUN-LOOPS` | a call that never ends, one more loop with each use |
| `RUN-SILENT`, `RUN-FOCUS`, `RUN-STUCK`, `RUN-LEFT` | an answer that never comes, a page that keeps the mouse, a player who stays frozen or in the dark, objects left after the stop |

`called` counts what was reached. What is named under `not_called` was not tried. Values that nobody could read from the script are guessed; when a guessed call fails, that alone is no mistake.

## What it cannot show

Only Lua runs: JavaScript and C# are read, and `script_scope` lists them. There is no map, no collision, no picture and no sound; natives without a known answer return a neutral value and are listed under `defaulted`. Try in the game what a player sees and feels.
