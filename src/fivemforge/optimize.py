"""What a resource costs a player and the server: loops counted by running them, faults of the slow kind, textures, models, streaming."""
from __future__ import annotations

from collections import Counter
from pathlib import Path

from . import budgets, cost, lint, resources
from .assets import inspect
from .lint import rank, streams
from .server import quote
from .util import ForgeError, clip

STREAM_LIMIT = 65535
MODEL_AUTO_LIMIT = 40
LEVELS = {"error": 100, "warning": 60, "info": 20}
FILES = ("STREAM", "TEX", "MODEL", "ASSET", "YMAP", "MAP")  # rules about files: they are measured here
MIB = 1048576


class Bill:
    """The rows of one answer: what is wrong or dear, each with what it costs in words."""

    def __init__(self):
        self.rows: list[tuple[float, dict]] = []

    def add(self, category: str, level: str, rule: str, at: str, message: str, fix: str, weight: float = 0, costs: str = "") -> None:
        row = {"category": category, "level": level, "rule": rule, "at": at, "message": message, **({"cost": costs} if costs else {}), "fix": fix}
        self.rows.append((LEVELS[level] + min(weight, 35), row))

    def count(self, category: str, level: str) -> int:
        return sum(r["category"] == category and r["level"] == level for _, r in self.rows)

    def status(self, category: str) -> str:
        return "bad" if self.count(category, "error") else "look" if self.count(category, "warning") else "good"

    def sorted(self) -> list[dict]:
        return [r for _, r in sorted(self.rows, key=lambda x: -x[0])]


def _scripts(bill: Bill, res_list: list, root: Path, edition: str) -> None:
    for f in lint.run(res_list, edition=edition, root=root).findings:
        if rank.why(f) != "slow" or f["rule"].startswith(FILES):
            continue
        at = f"{f['file']}:{f['line']}" if f.get("file") and f.get("line") else f.get("file") or ""
        at = "/".join(x for x in (f.get("resource"), at) if x)
        bill.add("page" if f["rule"].startswith(("NUI", "PERF-NUI")) else "scripts", f["level"], f["rule"], at, f["message"], f.get("fix", ""))


def _run(bill: Bill, seen: dict, res_list: list) -> None:
    """Loops that really ran in every frame: the finding that names one learns its cost, the others get a row."""
    own = {r.name for r in res_list}
    for loop in cost.loops(seen):
        spot, calls = cost.place(loop["name"]), max(loop["idle"][1], loop["most"][1])
        if not spot or spot[0] not in own or max(loop["idle"][0], loop["most"][0]) < cost.BUSY:
            continue
        res, file, first, last = spot
        inside = [i for i, (_, r) in enumerate(bill.rows) if r["category"] == "scripts" and r["at"].rpartition(":")[0] == f"{res}/{file}"
                  and first <= int(r["at"].rpartition(":")[2]) <= last]
        if inside:
            weight, row = bill.rows[inside[0]]
            bill.rows[inside[0]] = (weight + min(calls / 100, 20), {**{k: v for k, v in row.items() if k != "fix"}, "cost": cost.said(loop), "fix": row["fix"]})
        elif loop["idle"][0] >= cost.BUSY:
            bill.add("scripts", "warning" if calls > 5 * cost.FRAMES else "info", "COST-IDLE", f"{res}/{file}:{first}", "this loop never rests, also when nobody uses the resource",
                     "ask every half second (Wait(500)) for what it waits for; Wait(0) only while a player is near or a menu is open", calls / 100, cost.said(loop))
        elif calls > 40 * cost.FRAMES:
            bill.add("scripts", "info", "COST-PLACE", f"{res}/{file}:{first}", "this loop does much in every frame while a player is there",
                     "ask once, in front of the loop, for what does not change: PlayerPedId(), the coordinates of a shop", calls / 200, cost.said(loop))


def _textures(bill: Bill, known: dict, home: dict[Path, Path]) -> dict:
    """Memory of each streamed file and its pictures. Returns the sums."""
    total, huge, raw, over = 0.0, 0, 0, 0
    for fp, res in home.items():
        row = known.get(fp)
        if not row:
            continue
        physical, virtual = (row[5] or 0) / MIB, (row[4] or 0) / MIB
        peak, shrink = max(physical, virtual), f"fivemforge asset optimize {quote(res)}"
        total += physical + virtual
        thin = shrink if physical >= virtual else f"fivemforge asset lod {quote(fp)} --out <dir>"
        takes = f"{peak:.0f} MiB in the memory of every player who comes near"
        if peak > 48:
            over += 1
            bill.add("streaming", "error", "STREAM-OVER-48MIB", fp.name, "so large that textures around it stay blurry or vanish", thin, peak / 5, takes)
        elif peak > 16:
            over += 1
            bill.add("streaming", "error", "STREAM-OVER-16MIB", fp.name, "larger than the 16 MiB from which the server warns", thin, peak / 5, takes)
        elif peak > 12:
            bill.add("streaming", "warning", "STREAM-12-16MIB", fp.name, "close to the 16 MiB from which the server warns", shrink, 0, takes)
        for name, w, h, _, fmt, size in row[6] or ():
            if max(w, h) > 2048:
                huge += 1
                bill.add("textures", "warning", "TEX-HUGE", f"{fp.name}:{name}", f"{w}x{h} is more than anybody sees; 2048 is the most that is of use", f"{shrink} --max 1024",
                         size / MIB / 2, f"{size / MIB:.1f} MiB")
            elif fmt in ("A8R8G8B8", "A8B8G8R8", "RGBA") and w * h >= 256 * 256 and not name.lower().startswith("script_rt"):
                raw += 1
                bill.add("textures", "warning", "TEX-UNCOMPRESSED", f"{fp.name}:{name}", f"{w}x{h} without compression ({fmt})", shrink, size / MIB / 2,
                         f"{size / MIB:.1f} MiB, about {size / MIB / 4:.1f} when compressed")
    return {"mib": total, "huge": huge, "raw": raw, "over": over}


def _model(bill: Bill, fp: Path, m: dict) -> None:
    ext, kind = fp.suffix.lower(), "weapon" if "weapon" in fp.stem.lower() else "clothing" if "^" in fp.name else "prop"
    lods, calls = m.get("lods") or {}, len(m.get("materials") or ())
    first = lods.get("high") or (next(iter(lods.values())) if lods else None)
    tris = first["triangles"] if first else 0

    def row(level: str, rule: str, message: str, fix: str) -> None:
        bill.add("models", level, rule, fp.name, message, fix, tris / 20000, f"{tris:,} triangles in {calls} draw call{'s' if calls != 1 else ''}, in every frame it is seen")

    if ext == ".yft":
        if tris > 120000:
            row("error" if tris > 150000 else "warning", "MODEL-VEH-TRIS", "more triangles than a car needs: 60,000 to 120,000 look good from near by",
                "thin out the heaviest parts in Blender and keep L1 to L4")
    elif verdict := budgets.judge(kind, "triangles", tris):
        row(verdict[0], "MODEL-TRIS", verdict[1], f"fivemforge asset lod {quote(fp)} --out <dir> --max-tris 7000" if ext == ".ydr" else "fewer triangles in Blender")
    if ext == ".ydr" and len(lods) == 1 and tris > 1500:
        row("warning", "MODEL-ONE-LOD", "it has one level and is drawn whole at every distance", f"fivemforge asset lod {quote(fp)} --out <dir> --med 0.5 --low 0.2")
    if ext == ".ydr" and calls > 6:
        row("warning", "MODEL-DRAW-CALLS", f"{calls} materials are {calls} draw calls; up to 6 are good for a prop", "put materials together on shared textures")
    if any("Colour0" not in layout for layout in m.get("vertex_layouts") or ()):
        row("warning", "MODEL-NO-COLOUR0", "the vertex colour Colour0 is missing", "in Sollumz: Add Missing Color Attributes, then export again")


def _models(bill: Bill, paths: list[Path]) -> tuple[int, int] | None:
    """(models looked at, files that cannot be read), or None when nothing could be looked at."""
    try:
        infos = inspect(paths)
    except ForgeError:
        return None
    seen = unread = 0
    for fp, info in zip(paths, infos, strict=False):
        if info.get("kind"):
            continue
        if not info.get("ok"):
            unread += 1
            bill.add("models", "error", "MODEL-UNREADABLE", fp.name, f"cannot be read: {info.get('error') or 'no model in it'}", f"fivemforge asset check {quote(fp)}")
            continue
        for m in info.get("models") or ():
            seen += 1
            _model(bill, fp, m)
    return seen, unread


def _in_words(seen: dict | None, worst: list[dict], mib: float) -> str:
    parts = []
    if seen:
        idle = sum(r["natives"] for r in seen["idle"] if r["side"] == "client")
        busy = any(loop["idle"][0] >= cost.BUSY for loop in cost.loops(seen))
        parts.append(f"while nobody uses it, it calls the game {idle:.0f} times a second on each player's PC" if idle >= 1 else "while nobody uses it, it does nothing on a player's PC")
        parts += ["a loop runs in every frame all the time"] if busy else []
        parts += [f"{', '.join(seen['failed'])} reported errors while starting (fivemforge boot shows them), so these numbers may be too low"] if seen["failed"] else []
    if mib >= 1:
        parts.append(f"its models and textures take {mib:.0f} MiB of memory")
    parts.append(f"the most expensive place is {worst[0]['at']}" if worst else "nothing expensive was found")
    text = "; ".join(parts)
    return text[0].upper() + text[1:]


def look(target: str, *, edition: str = "legacy", deep: bool = False, limit: int = 20, libs=(), framework=None) -> dict:
    p = Path(target).resolve()
    if not p.exists():
        raise ForgeError(f"no such resource or server folder: {p}", "check the path")
    single = resources.is_resource(p)
    res_list = [resources.Resource(p)] if single else resources.find_resources(p)
    if not res_list:
        raise ForgeError(f"no FiveM resources found in {p}", "pass a resource folder (with fxmanifest.lua) or a server folder")
    bill, not_checked, seen = Bill(), [], None
    _scripts(bill, res_list, p, edition)
    if not deep and len(res_list) > cost.MANY:
        not_checked.append(f"what the loops of {len(res_list)} resources do: --deep runs them all")
    else:
        try:
            seen = cost.running(str(p), libs, framework)
            if not seen:
                not_checked.append("what the loops do: the test engine is not built yet (fivemforge setup sim)")
        except ForgeError as e:
            not_checked.append(f"what the loops do: {e}")
    if seen:
        _run(bill, seen, res_list)

    home = {r.path / rel: r.path for r in res_list for rel in streams.folder(r, "enhanced" if edition == "enhanced" else "legacy") if Path(rel).suffix.lower() in streams.STREAMED}
    ytds = sum(fp.suffix.lower() == ".ytd" for fp in home)
    sums = _textures(bill, streams.read(list(home)), home)
    if (most := max(ytds, len(home) - ytds)) > STREAM_LIMIT * 0.85:
        bill.add("streaming", "error" if most > STREAM_LIMIT else "warning", "STREAM-COUNT", p.name, f"{most:,} files of one kind; the game takes {STREAM_LIMIT:,}",
                 "leave out packs nobody uses", 30)
    paths = [fp for fp in home if fp.suffix.lower() in (".ydr", ".ydd", ".yft")]
    looked = _models(bill, paths) if paths and (deep or single and len(paths) <= MODEL_AUTO_LIMIT) else None
    if paths and looked is None:
        not_checked.append(f"triangles and levels of {len(paths)} models: --deep looks into them")

    rows = bill.sorted()
    worst = [r for r in rows if r["level"] != "info" or "cost" in r][:3]
    others = [r for r in rows if not any(r is w for w in worst)]
    bars = {"scripts": {"status": bill.status("scripts"), "good": "no loop in every frame while nobody uses it"},
            "page": {"status": bill.status("page"), "good": "no message to the page in every frame, no blur behind it"}}
    if home:
        bars |= {
            "textures": {"status": bill.status("textures"), "good": "at most 2048 px, compressed", "measured": f"{sums['huge']} too large, {sums['raw']} without compression"},
            "streaming": {"status": bill.status("streaming"), "good": "every file below 12 MiB in memory",
                          "measured": f"{ytds} texture files, {len(home) - ytds} others, {sums['over']} above 16 MiB"},
            "models": {"status": bill.status("models") if looked else "not looked at", "good": "a prop up to 7,000 triangles and 6 draw calls, with several levels",
                       "measured": f"{looked[0]} looked at, {looked[1]} not readable" if looked else f"{len(paths)} models"},
        }
    out = {"ok": not any(r["level"] == "error" for r in rows), "path": str(p), "edition": edition, "resources": len(res_list), "says": _in_words(seen, worst, sums["mib"])}
    if seen and (totals := cost.totals(seen)):
        out["each_second"] = clip(totals, 10, "one resource at a time shows its own")
    out |= {"most_expensive": worst, "bars": bars, "counts": dict(Counter(r["category"] for r in rows))}
    if others:
        out["others"] = clip(others, limit, f"--limit {len(others)} shows all")
    fix = next((r["fix"] for r in worst if r["fix"].startswith("fivemforge ") and "<" not in r["fix"]), None)
    scripts = bill.count("scripts", "warning") + bill.count("scripts", "error")
    return out | {"not_checked": [*not_checked, "milliseconds and frames on a real PC: `resmon true` in F8, or fivemforge live perf"],
                  "next": fix or (f"fivemforge check {quote(p)} --next" if scripts else "fivemforge guide optimization")}
