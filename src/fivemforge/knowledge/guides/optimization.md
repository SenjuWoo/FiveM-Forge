---
title: Optimization quality bars (code, NUI, textures, models, streaming)
summary: Concrete FiveM budgets and the step-by-step optimize workflow using optimize, asset optimize, asset lod and profile
group: code
keywords: optimization, optimise, quality bars, polycount, lod, draw calls, texture budget, 16 mib, 48 mib, resmon bars, scorecard, asset lod, decimate
---
Run `fivemforge optimize <resource or server> --deep` first to grade every category against these bars and get a ranked fix list.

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

1. **Scorecard**: `fivemforge optimize <target> --deep` (single resource or full server).
2. **Textures**: `fivemforge asset optimize <resource> --max 1024` (`--max 512` for clothing). Always inspect the copy with `asset view`.
3. **Model LODs**: `fivemforge asset lod <model.ydr> --out <dir> --med 0.5 --low 0.2` (add `--max-tris 7000` for oversized props; `--force` also rebuilds LODs the model has). It also sets the distances at which the levels change when the model had none. Everything else in the file stays as it was. `kept_whole` names materials that thinning would eat (decals with soft edges, glow, leaves), `little_gained` levels that are hardly lighter than the one before: leave those out with `--low 0`. `thin_after_max_tris` names what lost much of its surface to `--max-tris`: raise it. Check the output with `asset view`: thin and layered parts can break in the low level, `--low 0.35` keeps more.
4. **Scripts & NUI**: fix `PERF-LOOP-NATIVE`, `PERF-LOOP-EXPORT`, `PERF-BROADCAST-LOOP`, `CLIENT-IDLE-LOOP`, `NUI-SPAM`, and `PERF-NUI-BACKDROP`.
5. **Measure before & after**: capture `profiler saveJSON before.json` and `after.json` (or `fivemforge live perf`), then run `fivemforge profile after.json --compare before.json`.

Offline checks cannot prove live client FPS, GPU frametime, or real player-count `resmon`; report those as not tested until measured in the game.
