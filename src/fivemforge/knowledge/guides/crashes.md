---
title: What a crash says, and how to find its cause
summary: Read a crash dump and the logs of the game or the server with `fivemforge crash`, tell a player's PC from a fault of the server, and halve until the file is found
group: server
keywords: crash, dump, dmp, gamelog, crash hash, crash name, game crashed, server crashed, has stopped working, stopped responding, not responding, pool full, driver crash, nvwgf2umx, error signature, client log, CitizenFX_log
---
```
fivemforge crash
```

It takes the newest crash of FiveM on this PC. A player sends you two files from `%LOCALAPPDATA%\FiveM\FiveM.app`: the newest `.dmp` from `crashes` with its `.gamelog`, and the newest file from `logs`:

```
fivemforge crash his.dmp --log CitizenFX_log_2026-05-01T180000.log --server myserver
```

With `--server` it names the maps that have files where the player stood. `fivemforge crash --list` shows all crashes here: the same place in the program twice is no accident.

## What the answer means

| `kind` | It means |
|---|---|
| `stopped responding` | the game stood still for too long and FiveM ended it: a client script without `Wait`, or a load the PC could not do in time |
| `graphics error` | drawing failed for good; the reason stands in the log |
| `ended itself` | FiveM noticed an error it cannot go on with; the log has the text |
| `crash` | the program used something that is not there: mostly a model, texture, collision or data file, or a full pool |
| `page` | the browser that draws the pages ran out of memory |

- `at` is the place in the program, as the window of the crash shows it: `GTA5_b3889.exe+16AD887`. It names no file. Two players with the same place after the same action have the same cause.
- `whose` tells a player's PC from the server. A graphics driver, a plugin or a security program is his PC, unless it happens to everybody at one spot.
- `suspects` come from what was full, what the log named last, and what lies at the place. They are where to look first, no proof.
- Rows with `"sure": "reported"` rest on what people see again and again, not on a line of code.
- The three words such as `alpha-carbon-burger` stand for the same place in the program. They cannot be turned back into it; ask for the dump.

## The server crashed

```
fivemforge crash myserver
fivemforge crash fxserver.log
```

The first is for a server the forge started. At a hoster take the log from the panel or from `txData/default/logs`. A log that ends without an error was ended from outside, ran out of memory, or the program crashed: the panel or txAdmin has the reason of the stop. A resource that restarts itself or something it depends on can take the whole server down.

## Find the file

1. `fivemforge check <resources>`: broken, oversized and doubled files, without the game.
2. Do the action that crashed again. It has to crash every time, or you cannot see a repair.
3. Take half of the asset resources out, do it again, go on with the half that crashes. Eight rounds are enough for 200 resources.
4. Repair or remove the file, put the rest back.
