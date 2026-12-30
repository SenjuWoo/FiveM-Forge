---
title: From a wish to finished work
summary: How to ask, what the four kinds of answers mean, keep the steps as a job, go on another day or with another model
group: start
keywords: next step, what now, job file, continue, resume, plan, route, menu, wish, how to ask, steps
---
## Ask

One wish for each call: the thing, and what should happen. `fivemforge plan "a shop where players buy fishing gear, for qbox"` says more than `plan "help with my shop"`. Name what you have: the framework, the file, the error text. English is understood best, German and Spanish well. Slang and typing errors are fine; what a word was taken for stands under `understood`.

| `kind` | What it means | What to do |
|---|---|---|
| `do` | the way is clear | run the `steps` in order, `next` is the first |
| `choose` | several ways fit | take the line under `choose` that says what is wanted and run its `next`. None fits: ask the person, or say it in other words |
| `ask` | no thing was named | put the `question` to the person |
| `gap` | no tool makes this | say so. `note` says why, `choose` what comes nearest, `by_hand` what a person can do |

`fivemforge plan --menu` lists everything by area, `fivemforge plan --route <id>` opens one route.

## Keep it as a job

```
fivemforge plan "a taxi job for esx" --start .     # the steps go into .fivemforge-jobs.json of this folder
fivemforge next                                     # what is done, what is checked, the one command to run now
```

Run what `next` says, in that folder. `new`, `check`, `test`, `boot` and `package` tick their steps by themselves; for a step you do by hand there is `fivemforge next --done`, and `--skip` for one that is not needed. Several jobs live beside each other: `next --all`, `next --job 2`.

Everything stands in the file, nothing in the memory of a chat. Another model, or you next week, runs `fivemforge next` in the folder and goes on. `--note "the owner wants blue vans"` keeps what the files cannot say.

## Is anything of mine in it yet

`new` makes something that runs, not what was asked for. It remembers how its files looked, and `check`, `package` and `next` say `still_the_template` as long as nobody changed them. `make_it_yours` names the places to begin with: coordinates, names, prices, items. A job is finished when a person saw it in the game; `fivemforge next --finish` writes that down.

The two files `.fivemforge-jobs.json` and `.fivemforge-made.json` hold steps and checksums only. `package` leaves them out, and deleting them breaks nothing.
