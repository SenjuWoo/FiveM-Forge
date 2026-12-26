"""Unified optimization scorecard: code, NUI, textures, 3D models and streaming vs FiveM quality bars."""
from __future__ import annotations

from collections import Counter
from pathlib import Path

from . import budgets, lint, resources
from .assets import inspect
from .lint import streams
from .util import ForgeError, clip

CODE_RULES = {
    "CLIENT-IDLE-LOOP",
    "SERVER-FRAME-LOOP",
    "NET-EVENT-IN-LOOP",
    "PERF-LOOP-NATIVE",
    "PERF-LOOP-EXPORT",
    "PERF-BROADCAST-LOOP",
    "VISUAL-SETTING-LOOP",
    "TIMECYCLE-LEAK",
}
NUI_RULES = {"NUI-SPAM", "PERF-NUI-BACKDROP"}
STREAM_LIMIT = 65535
MODEL_AUTO_LIMIT = 40


def _grade(bars: dict[str, dict]) -> str:
    statuses = [b["status"] for b in bars.values() if b["status"] != "skipped"]
    fails = statuses.count("fail")
    watches = statuses.count("watch")
    if fails >= 2:
        return "F" if fails >= 3 else "D"
    if fails == 1:
        return "C"
    if watches >= 2:
        return "B"
    if watches == 1:
        return "B"
    return "A"


def _status(errs: int, warns: int) -> str:
    return "fail" if errs > 0 else "watch" if warns > 0 else "pass"


def _quote(p: Path) -> str:
    s = str(p)
    return f'"{s}"' if " " in s else s


def score(target: str, *, edition: str = "legacy", deep: bool = False, limit: int = 20) -> dict:
    p = Path(target).resolve()
    if not p.exists():
        raise ForgeError(f"no such resource or server folder: {p}", "check the path")
    is_single = resources.is_resource(p)
    res_list = [resources.Resource(p)] if is_single else resources.find_resources(p)
    if not res_list:
        raise ForgeError(f"no FiveM resources found in {p}", "pass a resource folder (with fxmanifest.lua) or a server folder")

    # 1. Code & NUI lint
    rep = lint.run(res_list, edition=edition, root=p)
    def _at(f: dict) -> str:
        loc = f.get("file") or ""
        if f.get("line"):
            loc = f"{loc}:{f['line']}" if loc else str(f["line"])
        return f"{f['resource']}/{loc}" if f.get("resource") and loc else (f.get("resource") or loc)
    code_hits = [f for f in rep.findings if f["rule"] in CODE_RULES]
    nui_hits = [f for f in rep.findings if f["rule"] in NUI_RULES]
    code_err = sum(1 for f in code_hits if f["level"] == "error")
    code_warn = sum(1 for f in code_hits if f["level"] == "warning")
    code_note = len(code_hits) - code_err - code_warn
    nui_warn = sum(1 for f in nui_hits if f["level"] == "warning")
    nui_note = len(nui_hits) - nui_warn

    # 2. Streaming & texture header scan (fast cached read)
    stream_files: list[Path] = []
    home: dict[Path, Path] = {}  # file -> its resource
    ytd_count = 0
    other_count = 0
    for r in res_list:
        for rel in streams.folder(r, "enhanced" if edition == "enhanced" else "legacy"):
            ext = Path(rel).suffix.lower()
            fp = r.path / rel
            if ext in streams.STREAMED:
                stream_files.append(fp)
                home[fp] = r.path
                if ext == ".ytd":
                    ytd_count += 1
                else:
                    other_count += 1

    known = streams.read(stream_files)
    tex_over_12 = 0
    tex_over_16 = 0
    tex_over_48 = 0
    uncomp_big = 0
    huge_tex = 0
    top_issues: list[tuple[int, dict]] = []

    for f in code_hits:
        sev = 100 if f["level"] == "error" else 70 if f["level"] == "warning" else 30
        top_issues.append((sev, {
            "category": "code",
            "level": f["level"],
            "rule": f["rule"],
            "at": _at(f),
            "message": f["message"],
            "fix": f.get("fix", ""),
        }))
    for f in nui_hits:
        sev = 60 if f["level"] == "warning" else 25
        top_issues.append((sev, {
            "category": "nui",
            "level": f["level"],
            "rule": f["rule"],
            "at": _at(f),
            "message": f["message"],
            "fix": f.get("fix", ""),
        }))

    model_paths: list[Path] = []
    for fp in stream_files:
        ext = fp.suffix.lower()
        if ext in (".ydr", ".ydd", ".yft"):
            model_paths.append(fp)
        row = known.get(fp)
        if not row:
            continue
        phys_mib = (row[5] or 0) / 1048576
        virt_mib = (row[4] or 0) / 1048576
        peak = max(phys_mib, virt_mib)
        if peak > 48:
            tex_over_48 += 1
            top_issues.append((110, {
                "category": "streaming",
                "level": "error",
                "rule": "STREAM-OVER-48MIB",
                "at": fp.name,
                "message": f"{peak:.1f} MiB unpacked ({'physical' if phys_mib >= virt_mib else 'virtual'}) causes texture loss",
                "fix": f"fivemforge asset optimize {_quote(home[fp])}" if phys_mib >= virt_mib else f"fivemforge asset lod {_quote(fp)} --out <dir>",
            }))
        elif peak > 16:
            tex_over_16 += 1
            top_issues.append((90, {
                "category": "streaming",
                "level": "error",
                "rule": "STREAM-OVER-16MIB",
                "at": fp.name,
                "message": f"{peak:.1f} MiB unpacked exceeds FiveM 16 MiB warning limit",
                "fix": f"fivemforge asset optimize {_quote(home[fp])}" if phys_mib >= virt_mib else f"fivemforge asset lod {_quote(fp)} --out <dir>",
            }))
        elif peak > 12:
            tex_over_12 += 1
            top_issues.append((45, {
                "category": "streaming",
                "level": "warning",
                "rule": "STREAM-12-16MIB",
                "at": fp.name,
                "message": f"{peak:.1f} MiB unpacked is close to the 16 MiB warning limit",
                "fix": f"fivemforge asset optimize {_quote(home[fp])}",
            }))
        for tname, w, h, mips, fmt, size in row[6] or ():
            if max(w, h) > 2048:
                huge_tex += 1
                top_issues.append((65, {
                    "category": "textures",
                    "level": "warning",
                    "rule": "TEX-HUGE",
                    "at": f"{fp.name}:{tname}",
                    "message": f"{w}x{h} {fmt} exceeds 2048 px max bar",
                    "fix": f"fivemforge asset optimize {_quote(home[fp])} --max 1024",
                }))
            elif fmt in ("A8R8G8B8", "A8B8G8R8", "RGBA") and w * h >= 256 * 256 and not tname.lower().startswith("script_rt"):
                uncomp_big += 1
                top_issues.append((55, {
                    "category": "textures",
                    "level": "warning",
                    "rule": "TEX-UNCOMPRESSED",
                    "at": f"{fp.name}:{tname}",
                    "message": f"{w}x{h} uncompressed {fmt} ({size / 1048576:.1f} MiB)",
                    "fix": f"fivemforge asset optimize {_quote(home[fp])}",
                }))

    # 3. Deep 3D model inspection (triangles, LODs, draw calls, Colour0)
    run_models = deep or (is_single and 0 < len(model_paths) <= MODEL_AUTO_LIMIT)
    model_err = 0
    model_warn = 0
    models_checked = 0
    unread = 0
    if run_models and model_paths:
        try:
            infos = inspect(model_paths)
        except ForgeError:
            infos = []
            run_models = False
        for fp, info in zip(model_paths, infos):
            if info.get("kind"):
                continue
            if not info.get("ok"):
                unread += 1
                model_err += 1
                top_issues.append((95, {
                    "category": "models",
                    "level": "error",
                    "rule": "MODEL-UNREADABLE",
                    "at": fp.name,
                    "message": f"cannot be read: {info.get('error') or 'no model in it'}",
                    "fix": f"fivemforge asset check {_quote(fp)}",
                }))
                continue
            ext = fp.suffix.lower()
            kind = "weapon" if "weapon" in fp.stem.lower() else "clothing" if "^" in fp.name else "prop"
            for m in info.get("models") or ():
                models_checked += 1
                lods = m.get("lods") or {}
                first = lods.get("high") or (next(iter(lods.values())) if lods else None)
                tris = first["triangles"] if first else 0
                dcalls = len(m.get("materials") or ())
                if ext == ".yft":
                    if tris > 150000:
                        model_err += 1
                        top_issues.append((88, {
                            "category": "models",
                            "level": "error",
                            "rule": "MODEL-VEH-TRIS",
                            "at": fp.name,
                            "message": f"{tris:,} triangles exceeds 150k vehicle L0 ceiling (good bar: 60k-120k)",
                            "fix": "decimate high-poly parts in Blender while keeping L1-L4 LODs",
                        }))
                    elif tris > 120000:
                        model_warn += 1
                        top_issues.append((50, {
                            "category": "models",
                            "level": "warning",
                            "rule": "MODEL-VEH-TRIS",
                            "at": fp.name,
                            "message": f"{tris:,} triangles above 120k vehicle L0 good bar",
                            "fix": "keep vehicle L0 within 60k-120k triangles",
                        }))
                else:
                    verdict = budgets.judge(kind, "triangles", tris)
                    if verdict:
                        lvl, msg = verdict
                        if lvl == "error":
                            model_err += 1
                        else:
                            model_warn += 1
                        top_issues.append((82 if lvl == "error" else 48, {
                            "category": "models",
                            "level": lvl,
                            "rule": "MODEL-TRIS",
                            "at": fp.name,
                            "message": msg,
                            "fix": f"fivemforge asset lod {_quote(fp)} --out <dir> --max-tris 7000" if ext == ".ydr" else "reduce mesh triangles in Blender",
                        }))
                if ext == ".ydr" and len(lods) == 1 and tris > 1500:
                    model_warn += 1
                    top_issues.append((52, {
                        "category": "models",
                        "level": "warning",
                        "rule": "MODEL-ONE-LOD",
                        "at": fp.name,
                        "message": f"{tris:,} triangles with only 1 LOD (draws full mesh at every distance)",
                        "fix": f"fivemforge asset lod {_quote(fp)} --out <dir> --med 0.5 --low 0.2",
                    }))
                if ext == ".ydr" and dcalls > 6:
                    model_warn += 1
                    top_issues.append((44, {
                        "category": "models",
                        "level": "warning",
                        "rule": "MODEL-DRAW-CALLS",
                        "at": fp.name,
                        "message": f"{dcalls} material draw calls (good bar: <= 6 for props)",
                        "fix": "merge materials onto shared textures/atlases",
                    }))
                if any("Colour0" not in vl for vl in m.get("vertex_layouts") or ()):
                    model_warn += 1
                    top_issues.append((38, {
                        "category": "models",
                        "level": "warning",
                        "rule": "MODEL-NO-COLOUR0",
                        "at": fp.name,
                        "message": "missing Colour0 vertex colour attribute",
                        "fix": "in Sollumz: Add Missing Color Attributes, then re-export",
                    }))

    stream_err = tex_over_48 + tex_over_16 + (1 if max(ytd_count, other_count) > STREAM_LIMIT else 0)
    stream_warn = tex_over_12 + (1 if max(ytd_count, other_count) > int(STREAM_LIMIT * 0.85) else 0)
    bars = {
        "code": {
            "status": _status(code_err, code_warn),
            "bar": "idle <= 0.02 ms, active <= 0.10 ms, 0 frame-loop wastes",
            "measured": f"{code_err} error(s), {code_warn} warning(s), {code_note} note(s)",
        },
        "nui": {
            "status": _status(0, nui_warn),
            "bar": "no Wait(0) NUI spam, avoid heavy backdrop-filter blur",
            "measured": f"{nui_warn} warning(s), {nui_note} note(s)",
        },
        "textures": {
            "status": _status(0, huge_tex + uncomp_big),
            "bar": "<= 2048 px (1024 veh, 512 cloth), BC1/BC3/BC5/BC7 + mips",
            "measured": f"{huge_tex} >2048px, {uncomp_big} uncompressed >=256px",
        },
        "streaming": {
            "status": _status(stream_err, stream_warn),
            "bar": "<= 12 MiB good, 12-16 watch, >16 warn, <55k of 65,535 files",
            "measured": f"{ytd_count} ytd, {other_count} other; {tex_over_48} >48MiB, {tex_over_16} >16MiB, {tex_over_12} 12-16MiB",
        },
        "models": (
            {
                "status": _status(model_err, model_warn),
                "bar": "prop <= 7k tris & <= 6 draw calls, veh L0 60k-120k, multi-LOD, Colour0",
                "measured": f"{models_checked} model(s) inspected{f', {unread} file(s) unreadable' if unread else ''}; {model_err} error(s), {model_warn} warning(s)",
            }
            if run_models
            else {
                "status": "skipped",
                "bar": "pass --deep to inspect triangles, LODs and draw calls inside models",
                "measured": f"{len(model_paths)} model file(s) not deeply inspected",
            }
        ),
    }
    top_issues.sort(key=lambda x: -x[0])
    issues = [row for _, row in top_issues]
    grade = _grade(bars)
    counts = Counter(row["category"] for row in issues)
    return {
        "ok": grade not in ("D", "F") and code_err == 0 and stream_err == 0,
        "path": str(p),
        "edition": edition,
        "resources": len(res_list),
        "grade": grade,
        "bars": bars,
        "issue_counts": dict(counts),
        "top_issues": clip(issues, limit, f"--limit {len(issues)} shows all"),
        "not_checked": "live client FPS, GPU frametime and real player-count resmon; measure with `resmon true` and `fivemforge live perf`",
        "next": "fivemforge guide optimization",
    }
