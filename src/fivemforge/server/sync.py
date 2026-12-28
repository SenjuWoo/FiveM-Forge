"""Bring server-side edits back into a git work copy and show every difference before a push.

    server sync            compares the files this update would send (since <ref>, default live) with what is on the server
    server sync --all      compares every tracked resource file
    server sync --apply    writes server-only changes and clean three-way merges into the work copy; conflicts carry markers

Read-only unless --apply. One SFTP session, same login as `server push`; missing /dynamic.json wait, no server stop.
"""
from __future__ import annotations

import re
import shutil
import subprocess
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

from ..util import NO_WINDOW, ForgeError, clip, which
from . import changes, connections, panel, push


def _panel_files(cands: list[str], panel_cfg: dict, far: dict[str, str], download_map: dict[str, str]) -> dict[str, bytes | None]:
    """Read server files through the panel's Client API (files/download -> signed URL) without SFTP."""
    remote: dict[str, bytes | None] = {}
    for n in cands:
        tries: list[str] = []
        raw = download_map.get(n)
        if raw:
            p = "/" + str(raw).replace("\\", "/").lstrip("/")
            if p != "/":
                tries.append(p)
        far_p = "/" + str(far.get(n) or "").replace("\\", "/").lstrip("/")
        if far_p != "/" and far_p not in tries:
            tries.append(far_p)
        got = None
        found = False
        for path in tries:
            data = panel.download_file(panel_cfg, path)
            if data is not None:
                got = data
                found = True
                break
        remote[n] = got if found else None
    return remote


def _merge_text(git_exe: str, base: bytes, ours: bytes, theirs: bytes, stage: Path) -> tuple[bytes | None, int, str]:
    """(merged bytes, conflicts, problem); merged includes diff3 markers when conflicts > 0; None when it cannot merge."""
    files = {}
    for name, data in (("ours", ours), ("base", base), ("theirs", theirs)):
        p = stage / f"merge-{name}"
        p.write_bytes(data)
        files[name] = p
    r = subprocess.run(
        [git_exe, "merge-file", "-p", "--diff3", "-L", "local", "-L", "base", "-L", "server",
         str(files["ours"]), str(files["base"]), str(files["theirs"])],
        capture_output=True, timeout=120, creationflags=NO_WINDOW, check=False,
    )
    if r.returncode < 0 or r.returncode > 127:
        return None, 1, (r.stderr.decode("utf-8", "replace").strip()[:200] or "git merge-file failed")
    return r.stdout, r.returncode, ""


def _homes(repo: Path, ch: changes.Changes, rev: str):
    """Every tracked file's resource name, from the manifests in the work copy and in `rev`."""
    tracked = changes._names(changes.git(repo, "ls-tree", "-r", "-z", "--name-only", rev))
    try:
        seen = changes._names(changes.git(repo, "ls-files", "-z", "--cached", "--others", "--exclude-standard"))
    except ForgeError:
        seen = tracked
    manifests = {f for f in (*tracked, *seen) if f.rsplit("/", 1)[-1] in changes.MANIFESTS}
    folders = sorted({m.rpartition("/")[0] + "/" for m in manifests if "/" in m}, key=len, reverse=True)
    if manifests.intersection(changes.MANIFESTS):
        folders.append("")

    def home(rel: str) -> str:
        folder = next((f for f in folders if rel.startswith(f)), None)
        if folder is None:
            return ""
        return folder.rstrip("/").rsplit("/", 1)[-1] or repo.name

    return tracked, home


def sync(repo_dir, target: str = "", *, base: str = "", info: str = "", port: int | None = None, since: str = "live",
         all_files: bool = False, apply: bool = False, test_dir: str | None = None, full: bool = False,
         no_activity: bool = False, panel_full_hours: float | None = None) -> dict:
    repo = Path(repo_dir).resolve()
    if not repo.is_dir():
        raise ForgeError(f"no folder {repo}", "give the repository folder with --server")
    cfg = connections.resolve_for(repo, target, base=base, info=info, port=port,
                                  allow_missing=bool(test_dir or base), remember_used=not test_dir)
    clean_base = cfg["base"]
    if not clean_base:
        raise ForgeError("server sync needs --base <remote resources folder> or a saved connection",
                         "fivemforge server connect user@host --base /resources, or pass --base /resources")
    clean_base = re.sub(r"/{2,}", "/", clean_base.replace("\\", "/")).rstrip("/") or "/"
    if re.match(r"[A-Za-z]:/", clean_base):
        raise ForgeError(f"--base {clean_base} is a folder of this PC",
                         "Git Bash turns /resources into such a path: write --base //resources, or --base resources")
    if ".." in clean_base.split("/"):
        raise ForgeError("--base must not hold ..", "name the folder as the SFTP program shows it")
    if test_dir:
        there = Path(test_dir).resolve()
        if there == repo or repo in there.parents or there in repo.parents:
            raise ForgeError("refusing --test folder equal to, inside, or parent of the repository", "use a separate temp folder outside the project")
        clean_base = clean_base.lstrip("/")
        if not (there / clean_base).is_dir():
            raise ForgeError(f"test folder {there} has no '{clean_base}' subfolder", "create the matching remote base directory in --test")
    ch = changes.read(repo, since)
    if since == "working":
        try:
            base_rev = changes.git(repo, "rev-parse", "--verify", "HEAD^{commit}").decode("ascii").strip()
            head_rev = base_rev
        except ForgeError as e:
            raise ForgeError("server sync needs at least one commit", "commit the work copy first, then run server sync --since live") from e
    else:
        base_rev, head_rev = ch.base_commit, ch.head_commit
    tracked, home = _homes(repo, ch, head_rev)
    tracked_set = set(tracked)
    owns = changes.profile(repo).get("server_owned") or ()
    local_pool = [n for n in dict.fromkeys([*ch.files, *ch.uncommitted]) if not changes.owned(n, owns)]
    full_pool = [n for n in tracked if (not ch.root or n.startswith(ch.root)) and home(n) and not changes.owned(n, owns)]
    cands = list(full_pool) if all_files else list(local_pool)
    odd = [n for n in cands if re.search(r'["\\\x00-\x1f]', n)]
    odd_set = set(odd)
    cands = [n for n in cands if n not in odd_set]

    panel_cfg = panel.settings(cfg) if all_files else None
    if panel_cfg is not None and panel_full_hours is not None:
        try:
            hours = float(panel_full_hours)
        except (TypeError, ValueError) as e:
            raise ForgeError(f"panel full check interval {panel_full_hours!r} is no number", "use hours, for example 24, or 0 to disable it") from e
        if hours < 0:
            raise ForgeError(f"panel full check interval {hours:g} is negative", "use hours, for example 24, or 0 to disable it")
        panel_cfg["full_hours"] = hours
    cursor_key = ""
    cursor_state = None
    cursor_update = None
    download_map: dict[str, str] = {}
    file_source = "none"
    file_fallback = ""
    activity_setup: list[str] = []
    activity_used = False
    activity_mode = ""
    activity_fallback = ""
    activity_reason = ""
    activity_entries: list[dict] = []
    activity_paths: list[str] = []
    activity_pages = 0
    activity_tracked = len(full_pool) if all_files else len(cands)

    def activity_out(fetched: int) -> dict:
        info = {"used": activity_used, "mode": activity_mode or "full",
                "panel": panel_cfg.get("url", "") if panel_cfg else "", "server": panel_cfg.get("server", "") if panel_cfg else "",
                "tracked": activity_tracked, "fetched": fetched, "pages": activity_pages,
                "source": file_source if fetched else "none"}
        if activity_mode == "incremental":
            info["entries"] = len(activity_entries)
            info["paths"] = len(activity_paths)
            if cursor_state and cursor_state.get("timestamp"):
                info["cursor"] = cursor_state["timestamp"]
        if activity_fallback:
            info["fallback"] = activity_fallback
        if file_fallback:
            info["file_fallback"] = file_fallback
        if activity_setup:
            info["setup"] = activity_setup
        if activity_reason:
            info["reason"] = activity_reason
        return info

    def cursor_for_newest(res: dict, *, full_at: str = "", keep_full_at: str = "") -> dict | None:
        now = panel.now_iso()
        newest = res.get("newest") if isinstance(res.get("newest"), dict) else None
        state = None
        if newest and newest.get("timestamp"):
            state = {"timestamp": str(newest["timestamp"]), "ids": [str(x) for x in (newest.get("ids") or []) if x],
                     "updated_at": now}
        elif res.get("ok") and panel_cfg is not None and activity_mode == "full":
            state = {"timestamp": now, "ids": [], "updated_at": now}
        if state is not None:
            state["full_at"] = full_at or keep_full_at or now
        return state

    def keep_same_ts(state: dict | None, old: dict | None) -> dict | None:
        if state and old and state.get("timestamp") == old.get("timestamp"):
            state["ids"] = list(dict.fromkeys([*(old.get("ids") or []), *(state.get("ids") or [])]))
        return state

    if panel_cfg is not None:
        cursor_key = panel.cursor_key(panel_cfg, clean_base)
        cursor_state = panel.load_cursor(repo, cursor_key)
        hours = float(panel_cfg.get("full_hours") or 0.0)
        periodic = False
        if cursor_state is not None:
            last_full = cursor_state.get("full_at") or ""
            if not last_full:
                periodic = hours > 0
            elif hours > 0:
                try:
                    previous = datetime.fromisoformat(last_full.replace("Z", "+00:00"))
                    if previous.tzinfo is None:
                        previous = previous.replace(tzinfo=timezone.utc)
                    periodic = (datetime.now(timezone.utc) - previous).total_seconds() >= hours * 3600
                except ValueError:
                    periodic = True
        if no_activity:
            activity_mode, activity_used, activity_reason = "full", False, "--no-activity"
        elif cursor_state is None or periodic:
            res = panel.fetch_activity(panel_cfg, full=True)
            activity_pages = int(res.get("pages") or 0)
            activity_mode, activity_used = "full", False
            activity_reason = "first full check" if cursor_state is None else "periodic full check"
            if res.get("ok") and not res.get("gap"):
                cursor_update = keep_same_ts(cursor_for_newest(res), cursor_state)
            elif res.get("ok") and res.get("gap"):
                activity_fallback = "activity log pruned or older than the last cursor"
                cursor_update = keep_same_ts(cursor_for_newest(res), cursor_state)
            else:
                activity_fallback = str(res.get("reason") or "activity feed unavailable")
        else:
            res = panel.fetch_activity(panel_cfg, cursor=cursor_state, full=False)
            activity_pages = int(res.get("pages") or 0)
            if res.get("ok") and not res.get("gap"):
                activity_entries = list(res.get("newer") or [])
                activity_paths = panel.extract_paths(activity_entries)
                variants = {
                    n: [n.removeprefix(ch.root),
                        f"{clean_base}/{n.removeprefix(ch.root)}".replace("//", "/") if clean_base else n.removeprefix(ch.root)]
                    for n in full_pool if n not in odd_set
                }
                matched_list, download_map = panel._match_paths(activity_paths, variants)
                matched = set(matched_list)
                local_valid = [n for n in local_pool if n not in odd_set]
                keep = matched | set(local_valid)
                cands = [n for n in full_pool if n not in odd_set and n in keep]
                for n in local_valid:
                    if n not in cands:
                        cands.append(n)
                activity_mode, activity_used = "incremental", True
                if activity_entries:
                    newest = panel.newest_cursor(activity_entries, full_at=cursor_state.get("full_at") or "")
                    if newest is not None:
                        newest["updated_at"] = panel.now_iso()
                        cursor_update = keep_same_ts(newest, cursor_state)
                if cursor_update is None and isinstance(res.get("newest"), dict) and res["newest"].get("timestamp"):
                    if panel._parse_ts(res["newest"]["timestamp"]) > panel._parse_ts(cursor_state.get("timestamp")):
                        cursor_update = keep_same_ts(cursor_for_newest(res, keep_full_at=cursor_state.get("full_at") or ""), cursor_state)
            elif res.get("ok") and res.get("gap"):
                activity_mode, activity_used = "full", False
                activity_fallback = "activity log pruned or older than the last cursor"
                if res.get("newest"):
                    cursor_update = keep_same_ts(cursor_for_newest(res), cursor_state)
            else:
                activity_mode, activity_used = "full", False
                activity_fallback = str(res.get("reason") or "activity feed unavailable")

    if panel_cfg is not None and activity_fallback and not activity_setup:
        low = activity_fallback.lower()
        if any(word in low for word in ("key", "401", "403", "404", "needed")):
            activity_setup = panel.setup_steps(panel_cfg)

    if not cands:
        if cursor_update:
            panel.save_cursor(repo, cursor_key, cursor_update)
        out = {"ok": True, "mode": "sync", "since": since,
               "scope": "all resource files" if all_files else f"files changed since {since}",
               "counts": {}, "note": "no resource files in this comparison",
               **({"connection": cfg["name"]} if cfg["name"] else {}),
               "next": f"fivemforge server deploy-plan {repo} --since {since}"}
        if panel_cfg is not None:
            out["activity"] = activity_out(0)
            if activity_used:
                out["note"] = "the panel activity feed reports no changed tracked resource files" + (
                    f" since {cursor_state['timestamp']}" if cursor_state and cursor_state.get("timestamp") else "")
        return out
    inside = {n: n.removeprefix(ch.root) for n in cands}
    far = {n: f"{clean_base}/{rel}".replace("//", "/") if clean_base else rel for n, rel in inside.items()}
    tracked_base = set(changes._names(changes.git(repo, "ls-tree", "-r", "-z", "--name-only", base_rev)))
    old = changes.blobs(repo, base_rev, [n for n in cands if n in tracked_base])
    new = changes.blobs(repo, head_rev, [n for n in cands if n in tracked_set])
    working = {n: (repo / n).read_bytes() if (repo / n).is_file() else None for n in cands}
    ours = {n: working[n] if working[n] is not None else new.get(n) for n in cands}

    stage = Path(tempfile.mkdtemp(prefix="forge-sync-"))
    remote: dict = {}
    strange: list[str] = []
    if panel_cfg is not None and activity_mode == "incremental" and not test_dir:
        try:
            remote = _panel_files(cands, panel_cfg, far, download_map)
            file_source = "panel"
        except panel.PanelError as e:
            file_fallback = str(e)
            file_source = "sftp"
            remote = {}
    if file_source != "panel":
        file_source = "sftp"
        if test_dir:
            srv, env = push._find_sftp_server()
            cmd, kw = [push._find_sftp(), "-D", srv], {"cwd": str(there), "env": env, "creationflags": NO_WINDOW}
        else:
            if not cfg["target"]:
                raise ForgeError("server sync needs <user@host> (or --test <folder>)",
                                 "fivemforge server connect user@host --base /resources, or fivemforge server sync user@host --base /resources")
            cmd, kw = [push._find_sftp(), "-P", str(int(cfg["port"])), "-o", "ServerAliveInterval=30", cfg["target"]], {}
        fetched = False
        try:
            run = push.Session(cmd, **kw)
            try:
                run.do([f'lcd "{stage.as_posix()}"'], 300)
                size_hint = sum(len(v or b"") for v in ours.values())
                said = run.do([f"get {push._pattern(far[n])} rem{i:05d}" for i, n in enumerate(cands)],
                              180 + size_hint / push.SLOWEST)
                remote = {n: (stage / f"rem{i:05d}").read_bytes() if (stage / f"rem{i:05d}").is_file() else None
                          for i, n in enumerate(cands)}
                fetched = True
            finally:
                run.close()
        finally:
            if not fetched:
                shutil.rmtree(stage, ignore_errors=True)
        strange = [x for x in said if not push.ABSENT.search(x)]
        if strange:
            shutil.rmtree(stage, ignore_errors=True)
            return {"ok": False, "mode": "sync", "since": since, "error": "could not read every file over SFTP",
                    "fix": "check --base, the account's read rights and the connection", "sftp_said": strange[:5], "exit": 1}

    same, local_changed, server_changed, merged_clean, conflicts = [], [], [], [], []
    only_local, missing_on_server, merge_kinds, merged_bytes = [], [], {}, {}
    git_exe = None
    try:
        for n in cands:
            mine, theirs, before = ours[n], remote[n], old.get(n)
            if theirs is None:
                (missing_on_server if before is not None else only_local).append(n)
                continue
            if mine is None:
                missing_on_server.append(n)
                continue
            if theirs == mine:
                same.append(n)
                continue
            if before is None:
                conflicts.append(n)
                merge_kinds[n] = "both_added"
                continue
            if theirs == before:
                local_changed.append(n)
                continue
            if mine == before:
                server_changed.append(n)
                continue
            # both sides changed since the baseline: three-way merge
            if b"\x00" in theirs or b"\x00" in mine or b"\x00" in before:
                conflicts.append(n)
                merge_kinds[n] = "binary"
                continue
            if git_exe is None:
                git_exe = which("git")
                if not git_exe:
                    raise ForgeError("git is not installed or not on PATH", "install git first")
            merged, count, problem = _merge_text(git_exe, before, mine, theirs, stage)
            if merged is None:
                conflicts.append(n)
                merge_kinds[n] = problem or "merge_failed"
                continue
            if count:
                conflicts.append(n)
                merge_kinds[n] = f"markers ({count})"
                merged_bytes[n] = merged
            else:
                merged_clean.append(n)
                merged_bytes[n] = merged
    finally:
        shutil.rmtree(stage, ignore_errors=True)

    stamp = time.strftime("%Y%m%d-%H%M%S")
    backup_dir = repo / ".fivemforge" / "sync-backup" / stamp
    theirs_dir = repo / ".fivemforge" / "sync-theirs" / stamp
    applied: list[str] = []

    def put(rel: str, data: bytes) -> None:
        dst = repo / rel
        if dst.is_file():
            b = backup_dir / rel
            b.parent.mkdir(parents=True, exist_ok=True)
            if not b.exists():
                b.write_bytes(dst.read_bytes())
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_bytes(data)
        applied.append(rel)

    if apply:
        for n in server_changed:
            put(n, remote[n])  # type: ignore[arg-type]
        for n in (*merged_clean, *(x for x in conflicts if x in merged_bytes)):
            put(n, merged_bytes[n])
        for n in conflicts:
            if n in merged_bytes:
                # markers were applied above; also keep the server side for a manual choice
                t = theirs_dir / n
                t.parent.mkdir(parents=True, exist_ok=True)
                t.write_bytes(remote[n])  # type: ignore[arg-type]
            else:
                t = theirs_dir / n
                t.parent.mkdir(parents=True, exist_ok=True)
                t.write_bytes(remote[n])  # type: ignore[arg-type]
    groups = {
        "same": same, "local_changed": local_changed, "server_changed": server_changed,
        "merged_clean": merged_clean, "conflicts": conflicts, "only_local": only_local,
        "missing_on_server": missing_on_server,
    }
    counts = {k: len(v) for k, v in groups.items()}
    if cursor_update:
        panel.save_cursor(repo, cursor_key, cursor_update)
    most = None if full else 40
    out: dict = {
        "ok": not conflicts,
        "mode": "sync",
        "since": since,
        "scope": "all resource files" if all_files else f"files changed since {since}",
        "base": clean_base,
        "counts": counts,
        **({"connection": cfg["name"]} if cfg["name"] else {}),
        **({"resources": sorted({home(n) for n in cands if home(n)})} if full else {}),
        **({"activity": activity_out(len(cands))} if panel_cfg is not None else {}),
    }
    for k, v in groups.items():
        if v:
            out[k] = v if full else clip(v, most)["items"]
            if len(out[k]) < len(v):
                out.setdefault("not_shown", []).append(f"{len(v) - len(out[k])} of {k}")
    if merge_kinds:
        out["merge_kinds"] = merge_kinds if full or len(merge_kinds) <= 30 else dict(list(merge_kinds.items())[:30])
    if odd:
        out["unsupported_names"] = odd[:most] if most else odd
    if apply:
        out["applied"] = len(applied)
        out["applied_files"] = applied if full else clip(applied, most)["items"]
        if backup_dir.exists():
            out["backup"] = str(backup_dir)
        if theirs_dir.exists():
            out["server_copies"] = str(theirs_dir)
        if conflicts:
            out["next"] = "open the files under conflicts (markers or server copies), resolve, then commit and push"
        elif applied:
            out["next"] = "review git diff, commit, then run fivemforge server push"
        else:
            out["next"] = (f"fivemforge server push --since {since}" if local_changed or only_local
                           else f"fivemforge server deploy-plan {repo} --since {since}")
    else:
        out["dry_run"] = True
        if conflicts:
            out["next"] = ("fivemforge server sync " + (cfg["name"] or cfg["target"] or "") + " --apply").replace("  ", " ") + " (adds conflict markers and server copies)"
        elif server_changed or merged_clean:
            out["next"] = ("fivemforge server sync " + (cfg["name"] or cfg["target"] or "") + " --apply").replace("  ", " ") + " (writes them into the work copy)"
        elif local_changed or only_local:
            out["next"] = f"fivemforge server push --since {since}"
        else:
            out["next"] = "nothing to sync"
    if conflicts:
        out["exit"] = 1
    if not apply and (server_changed or merged_clean):
        out["note"] = "dry run: nothing written; pass --apply to write server changes and clean merges into the work copy"
    return out
