"""Which script files of the resources a run of the engine executed, and which it cannot: JavaScript, C#, encrypted ones."""
from __future__ import annotations

from .util import fitting, read_text


def _script_kind(rel: str) -> str:
    low = rel.lower()
    if low.endswith(".lua"):
        return "Lua"
    if low.endswith((".js", ".mjs", ".cjs")):
        return "JavaScript"
    if low.endswith((".dll", ".cs")):
        return "C#"
    return "other"


def external_checks(targets: list) -> list[str]:
    checks: list[str] = []
    for r in targets:
        pkg = r.path / "package.json"
        if pkg.is_file() and '"test"' in read_text(pkg):
            line = f"{r.name}: npm test" if len(targets) > 1 else "npm test"
            if line not in checks:
                checks.append(line)
        if any(any(r.path.glob(pat)) for pat in ("*.slnx", "*.sln", "*.csproj")):
            line = f"{r.name}: dotnet test" if len(targets) > 1 else "dotnet test"
            if line not in checks:
                checks.append(line)
    return checks


def _fit_scope_files(files: list[dict], *, full: bool) -> tuple[list[dict], int]:
    if full:
        return files, 0
    keep = fitting(files, None, 20, 2200)
    shown = files[:keep]
    return shown, len(files) - len(shown)


def script_scope(targets: list, all_resources: list, *, full: bool, include_attempts: bool) -> dict | None:
    """Summarize Lua vs non-Lua scripts in the active run plan; None when only Lua scripts exist."""
    others = {r.name: r for r in all_resources}
    lua_files: set[str] = set()
    lua_attempts = 0
    non_lua: dict[str, dict] = {}
    for r in targets:
        if not r.manifest_path:
            continue
        for side in ("server", "client"):
            for f in r.script_files(side, others):
                if f.get("owner") != r.name or f.get("missing"):
                    continue
                rel = f.get("rel") or ""
                chunk = f.get("chunk") or f"@{r.name}/{rel}"
                kind = _script_kind(rel)
                if kind == "Lua":
                    lua_files.add(chunk)
                    lua_attempts += 1
                else:
                    row = non_lua.setdefault(chunk, {"file": chunk, "kind": kind, "sides": set()})
                    row["sides"].add(side)
    if not non_lua:
        return None
    counts: dict[str, int] = {}
    files = []
    for chunk in sorted(non_lua):
        row = non_lua[chunk]
        counts[row["kind"]] = counts.get(row["kind"], 0) + 1
        files.append({"file": row["file"], "kind": row["kind"], "sides": sorted(row["sides"])})
    shown, hidden = _fit_scope_files(files, full=full)
    checks = external_checks(targets)
    out: dict = {
        "lua_in_plan": len(lua_files),
        **({"lua_load_attempts": lua_attempts} if include_attempts else {}),
        "not_run": counts,
        "files": shown,
    }
    if hidden:
        out["not_shown"] = hidden
    if checks:
        out["checks"] = checks
    return out


def merge_scopes(scopes: list[dict], *, full: bool) -> dict | None:
    present = [s for s in scopes if s]
    if not present:
        return None
    not_run: dict[str, int] = {}
    by_file: dict[str, dict] = {}
    checks: list[str] = []
    lua_in_plan = 0
    for s in present:
        lua_in_plan += int(s.get("lua_in_plan") or 0)
        for kind, n in (s.get("not_run") or {}).items():
            not_run[kind] = not_run.get(kind, 0) + int(n)
        for f in s.get("files") or ():
            key = f["file"]
            if key not in by_file:
                by_file[key] = {"file": key, "kind": f["kind"], "sides": list(f["sides"])}
            else:
                by_file[key]["sides"] = sorted(set(by_file[key]["sides"]) | set(f["sides"]))
        for c in s.get("checks") or ():
            if c not in checks:
                checks.append(c)
    files = [by_file[k] for k in sorted(by_file)]
    shown, hidden = _fit_scope_files(files, full=full)
    out: dict = {"lua_in_plan": lua_in_plan, "not_run": not_run, "files": shown}
    if hidden:
        out["not_shown"] = hidden
    if checks:
        out["checks"] = checks
    return out
