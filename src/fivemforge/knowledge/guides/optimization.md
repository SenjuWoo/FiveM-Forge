---
title: Optimization quality bars (code, NUI, textures, models, streaming)
summary: Concrete FiveM budgets and the step-by-step optimize workflow using optimize, asset optimize, asset lod and profile
group: code
keywords: optimization, optimise, quality bars, polycount, lod, draw calls, texture budget, 16 mib, 48 mib, resmon bars, cost, asset lod, decimate
---
Run `fivemforge optimize <resource or server>` first. It runs the resource with one player in the test engine and answers in numbers:

- `says`: one sentence for a person.
- `each_second`: how often each resource calls the game while nobody uses it (`calls_idle`) and with a player at its busiest place (`calls_at_a_place`), and what it sends over the network and to its page. To compare: a loop that asks every second whether a player is near makes 2, one with `Wait(0)` that does the same 124 and more.
- `most_expensive`: the three places to look at first, each with what it costs and how to repair it. `others`: the rest.
- `bars`: `good`, `look` or `bad` for scripts, page, textures, streaming and models.

A loop in every frame is right while something is drawn or a key is awaited, and wrong when it goes on after that. `--deep` also runs a folder of more than 12 resources and looks into every model.

## Code & network bars

| Metric | Pass | Watch | Fail / fix |
|---|---|---|---|
| Client idle (`resmon true`) | `<= 0.02 ms` | `0.02–0.05 ms` | `> 0.05 ms` (`CLIENT-IDLE-LOOP`, `PERF-LOOP-NATIVE`, `PERF-LOOP-EXPORT`) |
| Client active (near point / UI open) | `<= 0.10 ms` | `0.10–0.50 ms` | `> 0.50 ms` sustained |
| Server event (excluding DB wait) | `<= 1.0 ms` | `1.0–5.0 ms` | `> 5.0 ms` (profile with `profiler record 500`) |
| Network idle | `0` events/s | periodic heartbeat | `Wait(0)` sends (`NET-EVENT-IN-LOOP`, `PERF-BROADCAST-LOOP`) |
| `SetVisualSettingFloat` | once on startup | — | inside loop (`VISUAL-SETTING-LOOP`) |

## Model & geometry bars (measured against GTA V build 3889)

| Asset kind | L0 / high triangles | Draw calls | LODs |
|---|---|---|---|
| Prop (`.ydr`) | `<= 7,000` (median 616) | `<= 6` | add Med/Low if single-LOD and > 1,500 tris |
| Interior model (`.ydr`) | `<= 6,000` (median 384) | `<= 8` | Med/Low for large shells/furniture |
| Clothing piece (`.ydd`) | `<= 3,800` (median 1,579; hair `<= 6,658`) | `<= 4` | lower LODs if > 3,000 tris |
| Vehicle L0 (`_hi.yft`) | `60k–120k` good | — | always keep L1/L2/L3/L4 (`20k–30k`, `5k–10k`, `500–1k`) |
| Whole interior | `<= 80 MiB` (`<= 150` warn) | — | split/share `.ytd` dictionaries |

Every drawable must carry `Colour0` vertex colours, valid normals facing outward, and simple collision bounds with type flags.

## Texture & streaming bars

| Asset / rule | Good | Watch / Warning |
|---|---|---|
| Single streamed file memory (unpacked) | `<= 12 MiB` | `12–16 MiB` watch, `> 16 MiB` server warn, `> 48 MiB` texture loss |
| Clothing textures | `512×512` (prints `1024`) | `> 1024` wasted |
| Vehicle `<model>.ytd` | `<= 1024×1024` (`2048` in `+hi.ytd` only) | `> 1024` in base `.ytd` is capped by client |
| Props / walls | `512–1024` | `4096` never shipped by vanilla props/weapons/peds |
| Format & mipmaps | BC1 opaque, BC3 alpha, BC5 normal, BC7 gradients + mips | uncompressed RGBA (except `script_rt_*`), missing mips |
| Streamed file count | well below `55,000` | limit is `65,535` (`.ytd` and other files separately) |

## Optimization loop

1. **Numbers**: `fivemforge optimize <target> --deep` (single resource or full server).
2. **Textures**: `fivemforge asset optimize <resource> --max 1024` (`--max 512` for clothing). Always inspect the copy with `asset view`.
3. **Model LODs**: `fivemforge asset lod <model.ydr> --out <dir> --med 0.5 --low 0.2` (add `--max-tris 7000` for oversized props; `--force` also rebuilds LODs the model has). Levels and distances the model has stay, and so does the rest of the file; a model with one level gets distances for its size, and so does one whose distances do not rise (`distances_were`). A folder keeps its folders. In the answer:
   - `not_needed`: a level that would not be lighter than the one before is not made. Game props often have a medium level of a few dozen triangles already.
   - `kept_whole`: thinning would eat these materials (decals with soft edges, glow, leaves), so the level keeps them. `little_gained`: the level is hardly lighter for it; leave it out with `--low 0`.
   - `thin_after_max_tris`: these lost much of their surface to `--max-tris`. `above_max_tris`: fewer was not possible without losing a material. Raise the number for both.
   - `skipped`: not written, with the reason.
   Check the output with `asset view`: thin and layered parts can break in the low level, `--low 0.35` keeps more.
4. **Scripts & NUI**: fix `PERF-LOOP-NATIVE`, `PERF-LOOP-EXPORT`, `PERF-BROADCAST-LOOP`, `CLIENT-IDLE-LOOP`, `NUI-SPAM`, and `PERF-NUI-BACKDROP`.
5. **Measure before & after**: capture `profiler saveJSON before.json` and `after.json` (or `fivemforge live perf`), then run `fivemforge profile after.json --compare before.json`.

Offline checks cannot prove live client FPS, GPU frametime, or real player-count `resmon`; report those as not tested until measured in the game.
