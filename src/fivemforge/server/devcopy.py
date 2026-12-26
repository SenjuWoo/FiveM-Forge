"""One-command local dev server clone (`server devcopy`) and safe deploy staging (`server deploy-plan`)."""
from __future__ import annotations

import fnmatch
import json
import os
import shutil
from pathlib import Path

from ..resources import find_resources, is_resource
from ..util import ForgeError, read_text, run_proc, which, write_text
from . import live

_STREAM_EXTS = {".ydr", ".ydd", ".yft", ".ytd", ".ymap", ".ytyp", ".ybn", ".ycd", ".ymt", ".awc", ".rel", ".ypt"}
_RECONNECT_EXTS = {".ymap", ".ytyp", ".ybn", ".ydd", ".ytd", ".ydr", ".yft", ".ymt"}


def _is_pure_stream(res) -> bool:
    try:
        m = res.manifest
    except ForgeError:
        return False
    has_scripts = bool(m.meta.get("shared_script") or m.meta.get("server_script") or m.meta.get("client_script"))
    has_stream = any(f.lower().endswith(tuple(_STREAM_EXTS)) for f in res.files)
    return (not has_scripts) and has_stream


def _link_dir(src: Path, dst: Path) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    if os.name == "nt":
        r = run_proc([os.environ.get("COMSPEC", "cmd.exe"), "/c", "mklink", "/J", str(dst), str(src)], timeout=30)
        if r["code"] != 0:
            raise ForgeError(f"could not create junction {dst} -> {src}", r.get("stderr") or r.get("stdout") or "check permissions")
    else:
        os.symlink(src, dst, target_is_directory=True)


def _topo_order(resources: list) -> list:
    by = {r.name.lower(): r for r in resources}
    seen: set[str] = set()
    visiting: set[str] = set()
    out: list = []

    def visit(r):
        key = r.name.lower()
        if key in seen or key in visiting:
            return
        visiting.add(key)
        try:
            deps = r.dependencies()
        except Exception:
            deps = []
        for d in deps:
            if d.lower() in by:
                visit(by[d.lower()])
        visiting.discard(key)
        seen.add(key)
        out.append(r)

    for r in sorted(resources, key=lambda x: x.name.lower()):
        visit(r)
    return out


def devcopy(src, out, *, link_streams: bool = False, keep_encrypted: bool = False, port: int = 30120, force: bool = False) -> dict:
    """Create a safe loopback development clone of a server/resources folder with forge-live installed."""
    src_p = Path(src).resolve()
    out_p = Path(out).resolve()
    if not src_p.exists():
        raise ForgeError(f"no source folder {src_p}", "pass a server folder or resources folder")
    if out_p.exists() and any(out_p.iterdir()) and not force:
        raise ForgeError(f"{out_p} is not empty", "pick a new folder or pass --force")
    if src_p in out_p.parents:
        raise ForgeError("output folder cannot be inside the source folder", "pick a folder outside it")

    res_root = src_p / "resources" if (src_p / "resources").is_dir() and not is_resource(src_p) else src_p
    found = find_resources(res_root)
    if not found:
        raise ForgeError(f"no resources found under {res_root}", "pass a folder containing FiveM resources")

    out_res = out_p / "resources"
    out_res.mkdir(parents=True, exist_ok=True)
    copied, linked, skipped, sql_files = [], [], [], []
    kept = []

    for res in found:
        encrypted = (res.path / ".fxap").is_file()
        if encrypted and not keep_encrypted:
            skipped.append(res.name)
            continue
        rel_cat = res.path.relative_to(res_root)
        dst = out_res / rel_cat
        if dst.exists() or dst.is_symlink():
            if dst.is_symlink():
                dst.unlink()
            else:
                shutil.rmtree(dst)
        if link_streams and _is_pure_stream(res):
            _link_dir(res.path, dst)
            linked.append(res.name)
        else:
            shutil.copytree(res.path, dst, ignore=shutil.ignore_patterns(".git", "node_modules"))
            copied.append(res.name)
        kept.append(res)
        for f in res.files:
            if f.lower().endswith(".sql"):
                sql_files.append(f"{res.name}/{f}")

    ordered = _topo_order(kept)
    ensures = "\n".join(f"ensure {r.name}" for r in ordered)
    cfg_text = (
        "# Local loopback development server created by FiveM-Forge\n"
        "exec secrets.cfg\n"
        f'endpoint_add_tcp "127.0.0.1:{int(port)}"\n'
        f'endpoint_add_udp "127.0.0.1:{int(port)}"\n'
        "sv_maxClients 8\n"
        'sv_master1 ""\n'
        "onesync on\n"
        f'sv_hostname "{src_p.name} (local dev)"\n'
        "\n"
        f"{ensures}\n"
    )
    write_text(out_p / "server.cfg", cfg_text)
    if not (out_p / "secrets.cfg").exists():
        write_text(
            out_p / "secrets.cfg",
            "# Type your own FiveM license key from https://portal.cfx.re/servers/registration-keys\n"
            'set sv_licenseKey ""\n'
            'set mysql_connection_string "mysql://root@127.0.0.1/fivem_dev?charset=utf8mb4"\n',
        )
    live_info = live.install(out_p)
    return {
        "ok": True,
        "server": str(out_p),
        "copied": len(copied),
        "linked_streams": len(linked),
        "skipped_encrypted": skipped,
        "sql_files": sql_files[:20],
        "forge_live": live_info["installed"],
        "next": f'put your license key into "{out_p / "secrets.cfg"}", then: fivemforge server start "{out_p}"',
    }


def _match_any(rel_path: str, patterns: list[str]) -> bool:
    norm = rel_path.replace("\\", "/")
    return any(fnmatch.fnmatch(norm, p.replace("\\", "/")) or fnmatch.fnmatch(Path(norm).name, p) for p in patterns)


def deploy_plan(repo_dir, *, since: str = "HEAD~1", out=None, full: bool = False) -> dict:
    """List changed files since a git ref, group by resource, block server-owned files, and optionally stage safe files."""
    repo = Path(repo_dir).resolve()
    if not repo.is_dir():
        raise ForgeError(f"no folder {repo}", "give a git repository folder")
    git_exe = which("git")
    if not git_exe:
        raise ForgeError("git is not installed or not on PATH", "install git first")

    profile: dict = {}
    pf = repo / ".fivemforge.json"
    if pf.is_file():
        try:
            data = json.loads(read_text(pf))
            if isinstance(data, dict):
                profile = data
        except (OSError, ValueError):
            pass

    changed_rows: list[tuple[str, str]] = []
    if since == "working":
        r = run_proc([git_exe, "-C", str(repo), "status", "--porcelain", "-z"], timeout=30)
        if r["code"] != 0:
            raise ForgeError("git status failed", r.get("stderr") or r.get("stdout") or "check git repo")
        parts = [p for p in r["stdout"].split("\0") if p]
        i = 0
        while i < len(parts):
            entry = parts[i]
            i += 1
            if len(entry) < 4:
                continue
            st = entry[:2].strip()
            path_part = entry[3:].replace("\\", "/")
            if "R" in st or "C" in st:
                if i < len(parts):
                    i += 1  # skip old rename source path
            status = "A" if ("?" in st or "A" in st) else ("D" if "D" in st else "M")
            changed_rows.append((status, path_part))
    else:
        r = run_proc([git_exe, "-C", str(repo), "diff", "--name-status", "--no-renames", "-z", f"{since}..HEAD"], timeout=30)
        if r["code"] != 0:
            raise ForgeError(f"git diff {since}..HEAD failed", r.get("stderr") or "check the --since ref")
        tokens = r["stdout"].split("\0")
        for j in range(0, len(tokens) - 1, 2):
            st, rel_p = tokens[j].strip(), tokens[j + 1].replace("\\", "/")
            if rel_p:
                status = "A" if st.startswith("A") else ("D" if st.startswith("D") else "M")
                changed_rows.append((status, rel_p))

    server_owned = [str(p) for p in (profile.get("server_owned") or ())]
    full_restart_set = {str(x).lower() for x in (profile.get("full_restart_resources") or ())}
    res_root = repo / "resources" if (repo / "resources").is_dir() and not is_resource(repo) else repo
    all_res = find_resources(res_root)
    res_by_prefix = sorted(
        [(res.path.relative_to(repo).as_posix() + "/", res.name) for res in all_res if repo in res.path.parents],
        key=lambda x: -len(x[0]),
    )

    safe_files, new_files, blocked, deleted, not_for_server = [], [], [], [], []
    touched_resources: set[str] = set()
    reconnect = False
    seen_paths: set[str] = set()

    for status, rel in changed_rows:
        if rel in seen_paths:
            continue
        seen_paths.add(rel)
        if _match_any(rel, server_owned):
            blocked.append(rel)
            continue
        matched_res = next((rname for prefix, rname in res_by_prefix if rel.startswith(prefix)), None)
        if not matched_res:
            not_for_server.append(rel)
            continue
        full_p = repo / rel
        if status == "D" or not full_p.is_file():
            deleted.append(rel)
            continue
        safe_files.append(rel)
        if status == "A":
            new_files.append(rel)
        if full_p.suffix.lower() in _RECONNECT_EXTS:
            reconnect = True
        touched_resources.add(matched_res)

    full_restart = bool(full_restart_set & {r.lower() for r in touched_resources})
    restart_cmds = ["full server restart"] if full_restart else [f"ensure {r}" for r in sorted(touched_resources)]

    result: dict = {
        "ok": True,
        "since": since,
        "changed_total": len(seen_paths),
        "safe_files": safe_files if full else safe_files[:50],
        "new_files": new_files if full else new_files[:50],
        "not_for_the_server": not_for_server if full else not_for_server[:50],
        "blocked_server_owned": blocked,
        "deleted": deleted,
        "resources": sorted(touched_resources),
        "full_restart_required": full_restart,
        "reconnect_required": reconnect,
        "restart_commands": restart_cmds,
    }
    if len(safe_files) > len(result["safe_files"]):
        result["not_shown"] = f"{len(safe_files) - len(result['safe_files'])} more: --full"

    if out:
        out_p = Path(out).resolve()
        out_p.mkdir(parents=True, exist_ok=True)
        for rel in safe_files:
            dst = out_p / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(repo / rel, dst)
        manifest = {
            "since": since,
            "files": safe_files,
            "new_files": new_files,
            "not_for_the_server": not_for_server,
            "blocked_server_owned": blocked,
            "deleted": deleted,
            "resources": sorted(touched_resources),
            "full_restart_required": full_restart,
            "reconnect_required": reconnect,
            "restart_commands": restart_cmds,
        }
        write_text(out_p / "DEPLOY.json", json.dumps(manifest, indent=2) + "\n")
        result["staged_to"] = str(out_p)
        result["manifest"] = str(out_p / "DEPLOY.json")
    return result
