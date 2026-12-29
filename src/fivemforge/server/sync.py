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

from ..util import NO_WINDOW, ForgeError, clip, shell_word, which
from . import changes, connections, panel, push


def _to_repo_rel(path: str, base: str, root: str) -> str:
    """A panel/server path turned into the repo-relative path (resources/... when root is resources/)."""
    p = str(path or "").replace("\\", "/").strip("/")
    b = str(base or "").replace("\\", "/").strip("/")
    if b and (p == b or p.startswith(b + "/")):
        rel = p[len(b):].strip("/")
    else:
        hay = "/" + p
        root_name = str(root or "").strip("/") or "resources"
        marker = "/" + root_name + "/"
        idx = hay.rfind(marker)
        if idx >= 0:
            rel = hay[idx + len(marker):]
        elif hay.startswith(marker):
            rel = hay[len(marker):]
        else:
            rel = p
    r = str(root or "").strip("/")
    return (r + "/" + rel).strip("/") if r else rel.strip("/")


def _under_root(rel: str, root: str) -> bool:
    if not rel:
        return False
    r = str(root or "").strip("/")
    return rel == r or rel.startswith(r + "/") if r else True


def _pack_of(rel: str, root: str) -> str:
    r = str(root or "").strip("/")
    inner = rel[len(r) + 1:] if r and rel.startswith(r + "/") else rel
    return inner.split("/", 1)[0] if inner else rel


BINARY_EXTS = frozenset({
    ".ytd", ".ydr", ".ydd", ".yft", ".ycd", ".ymap", ".ytyp", ".ymt", ".ybn", ".ynv", ".ydec", ".awc", ".rpf",
    ".dds", ".tga", ".bmp", ".png", ".jpg", ".jpeg", ".webp", ".gif", ".ico",
    ".ogg", ".mp3", ".wav", ".flac", ".itd", ".nft", ".ttf", ".otf", ".woff", ".woff2",
    ".bik", ".mp4", ".webm", ".zip", ".gz", ".bin", ".pak", ".dat",
})


def _is_binary_path(rel: str) -> bool:
    name = str(rel or "").rsplit("/", 1)[-1]
    return "." in name and ("." + name.rsplit(".", 1)[-1].lower()) in BINARY_EXTS


LS_LINE = re.compile(r"^([d\-l])\S{9}[+@.]?\s+\S+\s+\S+\s+\S+\s+\d+\s+[A-Za-z]{3}\s+\d{1,2}\s+(?:\d{1,2}:\d{2}|\d{4})\s+(.*)$")


def _sftp_ls(run, path: str) -> tuple[list[str], list[str], list[str], bool]:
    lines, said = run.capture([f"ls -ln {push._pattern(path)}"], 60)
    dirs: list[str] = []
    files: list[str] = []
    prefix = path.rstrip("/") + "/" if path and path != "/" else ""
    for line in lines:
        m = LS_LINE.match(line.strip())
        if not m:
            continue
        kind, name = m.group(1), m.group(2).strip()
        if not name or name in (".", ".."):
            continue
        if prefix and name.startswith(prefix):
            full = name
        elif path and path != "/":
            full = path.rstrip("/") + "/" + name
        else:
            full = "/" + name
        if kind == "d":
            dirs.append(full)
        elif kind == "-":
            files.append(full)
    return dirs, files, said, bool(lines)


def _sftp_inventory(run, base: str) -> list[str]:
    """Recursively list server files under base over the open SFTP session (fallback when panel files/list is unavailable)."""
    raw = str(base or "").replace("\\", "/").strip()
    if not raw or raw == "/":
        root = "/"
    elif raw.startswith("/"):
        root = "/" + raw.strip("/")
    else:
        root = raw.strip("/")
    queue = [root]
    seen: set[str] = set()
    out: list[str] = []
    first = True
    while queue and len(out) < panel.MAX_INVENTORY_FILES:
        directory = queue.pop(0)
        if directory in seen:
            continue
        seen.add(directory)
        dirs, files, said, saw_output = _sftp_ls(run, directory)
        if first:
            if said:
                raise ForgeError(f"SFTP could not list {directory}: {said[0][:200]}", "check --base and the account's read rights")
            if not saw_output:
                raise ForgeError(f"SFTP listing of {directory} returned no output", "the local SFTP client did not report its listing; panel files/list is the reliable inventory")
        first = False
        out.extend(files[:max(0, panel.MAX_INVENTORY_FILES - len(out))])
        queue.extend(sub for sub in dirs if sub not in seen)
    return out


def _panel_files(cands: list[str], panel_cfg: dict, far: dict[str, str], download_map: dict[str, str]) -> dict[str, bytes | None]:
    """Read server files through the panel's Client API (files/download -> signed URL) without SFTP.

    Small change sets are read in order; larger full scans use a few workers so maps and clothing
    packs do not turn into thousands of serial round trips.
    """
    def one(n: str) -> bytes | None:
        tries: list[str] = []
        raw = download_map.get(n)
        if raw:
            p = "/" + str(raw).replace("\\", "/").lstrip("/")
            if p != "/":
                tries.append(p)
        far_p = "/" + str(far.get(n) or "").replace("\\", "/").lstrip("/")
        if far_p != "/" and far_p not in tries:
            tries.append(far_p)
        for path in tries:
            data = panel.download_file(panel_cfg, path)
            if data is not None:
                return data
        return None

    if len(cands) <= 24:
        return {n: one(n) for n in cands}
    from concurrent.futures import ThreadPoolExecutor
    workers = min(8, len(cands))
    with ThreadPoolExecutor(max_workers=workers) as pool:
        return dict(zip(cands, pool.map(one, cands)))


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
         no_activity: bool = False, panel_full_hours: float | None = None, include_untracked: bool = False) -> dict:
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
    prof = changes.profile(repo)
    include_untracked = bool(include_untracked) or bool(prof.get("include_untracked"))
    panel_settings = panel.settings(cfg)
    panel_cfg = panel_settings if all_files else None
    valid_since = bool(since) and not since.startswith("-") and not any(c in since for c in "\n\r\x00")
    git_repo = False
    head_hint = ""
    baseline_hint = ""
    try:
        changes.git(repo, "rev-parse", "--is-inside-work-tree")
        git_repo = True
    except ForgeError as e:
        if "not installed" in str(e):
            raise
    if git_repo:
        try:
            head_hint = changes.git(repo, "rev-parse", "--verify", "HEAD^{commit}").decode("ascii", "replace").strip()
        except ForgeError:
            head_hint = ""
        if head_hint:
            if since == "working":
                baseline_hint = head_hint
            elif valid_since:
                try:
                    baseline_hint = changes.git(repo, "rev-parse", "--verify", f"{since}^{{commit}}").decode("ascii", "replace").strip()
                except ForgeError:
                    baseline_hint = ""
    panel_key_ready = bool(panel_settings and panel_settings.get("key"))
    panel_full_ready = bool(panel_key_ready and not test_dir)
    sftp_target_ready = bool(cfg.get("target") or test_dir)

    def prerequisites_out() -> dict:
        missing: list[str] = []
        if not git_repo:
            missing.append("git_repo")
        if git_repo and not head_hint:
            missing.append("commit")
        if git_repo and head_hint and valid_since and since != "working" and not baseline_hint:
            missing.append("baseline_ref")
        if not (panel_key_ready or sftp_target_ready):
            missing.append("panel_key or sftp_target")
        return {
            "git_repo": git_repo, "commit": bool(head_hint), "since": since,
            "baseline_ref": bool(baseline_hint) if valid_since else False,
            "baseline": baseline_hint[:12],
            "panel_key": panel_key_ready, "panel_full_scan": panel_full_ready,
            "sftp_target": sftp_target_ready,
            "file_sources": ([name for name, ok in (("panel", panel_key_ready), ("sftp", sftp_target_ready)) if ok]),
            "ready": not missing, "missing": missing,
        }

    if not git_repo:
        raise ForgeError(
            f"server sync needs a git work copy with one baseline commit (no git repository in {repo})",
            "one-time setup in the server folder: git init && git add -A && git commit -m \"baseline before panel sync\" && git tag live; then run fivemforge server sync --all --dry-run and check prerequisites and coverage",
            next="fivemforge server sync --all --dry-run", prerequisites=prerequisites_out())
    if not head_hint:
        raise ForgeError(
            f"server sync needs one baseline commit in {repo} (the repository has no commit yet)",
            "commit the first snapshot once: git add -A && git commit -m \"baseline before panel sync\" && git tag live; then run fivemforge server sync --all --dry-run",
            next="fivemforge server sync --all --dry-run", prerequisites=prerequisites_out())
    if valid_since and since != "working" and not baseline_hint:
        raise ForgeError(
            f"the baseline reference --since {since!r} does not exist in {repo}",
            f"create the baseline tag once: git tag {since} HEAD (or pass --since HEAD), then run fivemforge server sync --all --dry-run; keep update archives until coverage shows every folder is covered",
            next="fivemforge server sync --all --dry-run", prerequisites=prerequisites_out())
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
    owns = prof.get("server_owned") or ()
    local_pool = [n for n in dict.fromkeys([*ch.files, *ch.uncommitted]) if not changes.owned(n, owns)]
    full_pool = [n for n in tracked if (not ch.root or n.startswith(ch.root)) and home(n) and not changes.owned(n, owns)]
    cands = list(full_pool) if all_files else list(local_pool)
    odd = [n for n in cands if re.search(r'["\\\x00-\x1f]', n)]
    odd_set = set(odd)
    cands = [n for n in cands if n not in odd_set]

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
    tracked_under_root = [n for n in tracked if (not ch.root or n.startswith(ch.root))]
    tracked_root_set = set(tracked_under_root)
    inventory_source = ""
    inventory_known = False
    inventory_server_files = 0
    panel_inventory: list[dict] = []
    panel_inventory_error = ""
    server_only_files: list[str] = []
    untracked_packs: list[str] = []
    untracked_pack_counts: dict[str, int] = {}
    skipped_changes: list[str] = []
    included_untracked: list[str] = []
    periodic_due = False
    periodic_hours = 0.0
    periodic_last_full = ""

    def variants_for(names: list[str]) -> dict[str, list[str]]:
        return {
            n: [n.removeprefix(ch.root),
                f"{clean_base}/{n.removeprefix(ch.root)}".replace("//", "/") if clean_base else n.removeprefix(ch.root)]
            for n in names if n not in odd_set
        }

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
        periodic_hours = hours
        periodic_last_full = (cursor_state or {}).get("full_at") or ""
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
        periodic_due = periodic
        if no_activity:
            activity_mode, activity_used, activity_reason = "full", False, "--no-activity"
        elif cursor_state is None or periodic or include_untracked and not cursor_state["untracked"]:
            res = panel.fetch_activity(panel_cfg, full=True)
            activity_pages = int(res.get("pages") or 0)
            activity_mode, activity_used = "full", False
            activity_reason = ("first full check" if cursor_state is None else "periodic full check" if periodic
                               else "first full check with --include-untracked")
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
                activity_paths = sorted({*panel.extract_paths(activity_entries), *map(panel._norm_path, cursor_state["pending"])})
                activity_mode, activity_used = "incremental", True
                variants = variants_for(full_pool)
                matched_list, download_map = panel._match_paths(activity_paths, variants)
                matched = set(matched_list)
                local_valid = [n for n in local_pool if n not in odd_set]
                keep = matched | set(local_valid)
                cands = [n for n in full_pool if n not in odd_set and n in keep]
                for n in local_valid:
                    if n not in cands:
                        cands.append(n)
                known_variants = variants_for(tracked_under_root)
                raw_to_rel: dict[str, str] = {}
                hit: set[str] = set()
                panel._match_paths(activity_paths, known_variants, matched_paths=hit)
                for raw in activity_paths:
                    if raw in hit:
                        continue
                    rel = _to_repo_rel(raw, clean_base, ch.root)
                    if not rel or not _under_root(rel, ch.root) or rel in tracked_root_set:
                        continue
                    base_name = rel.rsplit("/", 1)[-1]
                    if raw.rstrip("/").rsplit("/", 1)[-1] == base_name:
                        raw_to_rel[rel] = raw
                    else:
                        raw_to_rel.setdefault(rel, raw)
                server_only_files = sorted(raw_to_rel.keys())
                untracked_packs = sorted({_pack_of(r, ch.root) for r in server_only_files})
                untracked_pack_counts = {p: sum(1 for r in server_only_files if _pack_of(r, ch.root) == p)
                                         for p in untracked_packs}
                inventory_source = "activity"
                inventory_known = True
                if include_untracked:
                    include_list = [r for r in server_only_files
                                    if r not in odd_set and "." in r.rsplit("/", 1)[-1]]
                    for r in include_list:
                        if r not in cands:
                            cands.append(r)
                        if r in raw_to_rel:
                            download_map.setdefault(r, raw_to_rel[r])
                    included_untracked = include_list
                    skipped_changes = [r for r in server_only_files if r not in include_list]
                else:
                    skipped_changes = list(server_only_files)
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

    if all_files and activity_mode != "incremental":
        inventory_raw: list[str] = []
        if panel_cfg is not None and not test_dir:
            try:
                inv = panel.inventory(panel_cfg, clean_base)
                panel_inventory = [item if isinstance(item, dict) else {"path": str(item), "is_file": True, "size": 0}
                                   for item in (inv.get("files") or [])]
                inventory_raw = [str(item.get("path") or "") for item in panel_inventory]
                inventory_source = "panel"
                inventory_known = True
            except panel.PanelError as e:
                panel_inventory_error = str(e)
                inventory_source = "panel-error"
                inventory_known = False
        elif test_dir:
            root_dir = there / clean_base.strip("/") if clean_base.strip("/") else there
            inventory_raw = []
            if root_dir.is_dir():
                for p in sorted(root_dir.rglob("*")):
                    if p.is_file():
                        rel_part = p.relative_to(root_dir).as_posix()
                        base_part = clean_base.strip("/")
                        inventory_raw.append("/" + (f"{base_part}/{rel_part}" if base_part else rel_part))
            inventory_source = "test_dir"
            inventory_known = True
        if inventory_known:
            rels: list[str] = []
            inv_raw_map: dict[str, str] = {}
            for raw_path in inventory_raw:
                rel = _to_repo_rel(raw_path, clean_base, ch.root)
                if rel and _under_root(rel, ch.root):
                    if rel not in rels:
                        rels.append(rel)
                    inv_raw_map.setdefault(rel, raw_path)
            inventory_server_files = len(rels)
            server_only_files = sorted(r for r in rels if r not in tracked_root_set)
            untracked_packs = sorted({_pack_of(r, ch.root) for r in server_only_files})
            untracked_pack_counts = {p: sum(1 for r in server_only_files if _pack_of(r, ch.root) == p)
                                     for p in untracked_packs}
            if include_untracked:
                include_list = [r for r in server_only_files if r not in odd_set]
                for r in include_list:
                    if r not in cands:
                        cands.append(r)
                    if r in inv_raw_map:
                        download_map.setdefault(r, inv_raw_map[r])
                included_untracked = include_list
                skipped_changes = [r for r in server_only_files if r not in include_list]
            else:
                skipped_changes = list(server_only_files)
            if panel_cfg is not None and not test_dir and cands:
                inv_paths = [str(item.get("path") or "") for item in panel_inventory]
                _, matched_inventory = panel._match_paths(inv_paths, variants_for(cands))
                for k, raw_path in matched_inventory.items():
                    download_map.setdefault(k, raw_path)
                for r in included_untracked:
                    if r in inv_raw_map:
                        download_map.setdefault(r, inv_raw_map[r])

    def remember(open_names: list[str]) -> None:
        """Move the bookmark in the panel's log. What a dry run found is still to be done, so it leaves the bookmark where it is;
        what a real run could not take over is kept beside it and read again next time."""
        skipped = skipped_changes if activity_mode == "incremental" else []
        state = cursor_update or (dict(cursor_state) if cursor_state and cursor_state["pending"] else None)
        if not state or not apply and (open_names or skipped):
            return
        state["pending"] = [f"{clean_base}/{n.removeprefix(ch.root)}".replace("//", "/") for n in (*open_names, *skipped)]
        state["untracked"] = include_untracked if activity_mode == "full" else bool((cursor_state or {}).get("untracked"))
        panel.save_cursor(repo, cursor_key, state)

    def again(*more: str) -> str:
        """This call once more, ready to copy."""
        words = ["fivemforge server sync", shell_word(cfg["name"] or cfg["target"]) if cfg["name"] or cfg["target"] else "",
                 "" if repo in (Path.cwd(), *Path.cwd().parents) else f"--server {shell_word(repo)}", "--all" if all_files else "",
                 "" if since == "live" else f"--since {shell_word(since)}", "--include-untracked" if include_untracked else "",
                 "--no-activity" if no_activity else "", f"--test {shell_word(test_dir)}" if test_dir else "", *more]
        return " ".join(w for w in words if w)

    def coverage_out() -> dict:
        most = None if full else 40

        def listed(values: list[str]) -> list[str]:
            return list(values) if most is None or len(values) <= most else list(values[:most])

        if not all_files:
            return {"scope": f"files changed since {since}", "tracked_files": len(cands),
                    "inventory": "changes", "complete": None, "include_untracked": include_untracked}
        so = listed(server_only_files)
        sk = listed(skipped_changes)
        cov: dict = {
            "inventory": inventory_source or "none",
            "inventory_known": inventory_known,
            "tracked_files": len(tracked_under_root),
            "server_files": (inventory_server_files if inventory_known and inventory_source != "activity" else None),
            "untracked_packs": untracked_packs,
            "untracked_pack_counts": untracked_pack_counts,
            "server_only_count": len(server_only_files),
            "server_only_files": so,
            "skipped_changes": {"count": len(skipped_changes), "paths": sk},
            "included_untracked": len(included_untracked),
            "include_untracked": include_untracked,
            "complete": bool(inventory_known and not skipped_changes),
        }
        if len(so) < len(server_only_files):
            cov["server_only_not_shown"] = f"{len(server_only_files) - len(so)} of {len(server_only_files)}: --full"
        if len(sk) < len(skipped_changes):
            cov["skipped_changes"]["not_shown"] = f"{len(skipped_changes) - len(sk)} of {len(skipped_changes)}: --full"
        warning = ""
        if not inventory_known:
            if panel_inventory_error:
                warning = f"server file inventory unavailable ({panel_inventory_error}); ignored/untracked packs are not covered"
            else:
                warning = "server file inventory unavailable; ignored/untracked packs are not covered (save a panel key or use --test)"
        elif skipped_changes:
            packs = ", ".join(untracked_packs[:8]) + ("..." if len(untracked_packs) > 8 else "")
            warning = (f"{len(skipped_changes)} server file(s) outside tracked candidates are not compared "
                       f"(packs: {packs or 'loose files'}); run with --include-untracked or set include_untracked in "
                       f".fivemforge.json, and keep update archives for those folders until covered")
        elif untracked_packs:
            packs = ", ".join(untracked_packs[:8]) + ("..." if len(untracked_packs) > 8 else "")
            warning = (f"{len(server_only_files)} untracked server file(s) in packs {packs} are included in this "
                       f"comparison but outside git; keep update archives for them until tracked")
        if warning:
            cov["warning"] = warning
        if untracked_packs:
            cov["update_archives"] = list(untracked_packs)
        if skipped_changes:
            cov["next"] = "fivemforge server sync --all --include-untracked"
            cov["ai_checklist"] = [
                "run a dry-run first and read prerequisites + coverage before applying",
                "make one baseline commit and tag live before calling any update archive obsolete",
                "keep update archives for: " + ", ".join(untracked_packs[:8]),
            ]
        elif untracked_packs:
            cov["ai_checklist"] = [
                "untracked packs are compared in this run; git still ignores them",
                "keep update archives for: " + ", ".join(untracked_packs[:8]) + " until they are tracked",
            ]
        cov["periodic_full_check"] = {
            "hours": periodic_hours,
            "last_full_at": periodic_last_full,
            "due": periodic_due,
            "needed": (f"a full server file read repeats every {periodic_hours:g} h to catch direct disk edits, "
                       f"pruned logs and untracked files" if periodic_hours > 0
                       else "off (--panel-full-hours 0); run server sync --all --no-activity for a full check"),
        }
        return cov

    def awareness_out(fetched: int) -> dict:
        dirty_paths: list[str] = []
        try:
            for _st, path in changes._status(repo):
                if path.startswith(".fivemforge/"):
                    continue
                if path not in dirty_paths:
                    dirty_paths.append(path)
        except ForgeError:
            pass
        recent: list[dict] = []
        try:
            raw = changes.git(repo, "log", "-5", "--pretty=format:%h%x1f%s%x1f%cI").decode("utf-8", "replace")
            for line in raw.splitlines():
                parts = line.split("\x1f")
                if len(parts) >= 2:
                    recent.append({"commit": parts[0], "subject": parts[1], "date": parts[2] if len(parts) > 2 else ""})
        except ForgeError:
            pass
        branch = ""
        try:
            branch = changes.git(repo, "rev-parse", "--abbrev-ref", "HEAD").decode("utf-8", "replace").strip()
        except ForgeError:
            pass
        live_tag: dict = {"name": "live", "exists": False, "commit": "", "matches_head": False}
        try:
            lc = changes.git(repo, "rev-parse", "--verify", "live^{commit}").decode("ascii", "replace").strip()
            live_tag = {"name": "live", "exists": True, "commit": lc[:12], "matches_head": bool(head_hint and lc == head_hint)}
        except ForgeError:
            pass
        if panel_settings and panel_settings.get("key") and not test_dir:
            state = panel.server_state(panel_settings)
            server_info: dict = {"running": state.get("running"), "state": state.get("state", "unknown")}
            if state.get("reason"):
                server_info["reason"] = state["reason"]
            if state.get("suspended"):
                server_info["suspended"] = True
        elif test_dir:
            server_info = {"running": None, "state": "unknown", "reason": "test_dir rehearsal"}
        elif panel_settings:
            server_info = {"running": None, "state": "unknown", "reason": "panel key is not saved"}
        else:
            server_info = {"running": None, "state": "unknown", "reason": "no panel connection saved"}
        if panel_cfg is not None:
            a = activity_out(fetched)
            act = {k: a[k] for k in ("used", "mode", "entries", "paths", "fetched", "source", "cursor", "reason",
                                     "fallback", "file_fallback") if k in a}
        else:
            act = {"mode": "not queried", "note": "run server sync --all --dry-run for the activity pass"}
        skipped_list = list(skipped_changes)
        skipped_bin = [p for p in skipped_list if _is_binary_path(p)]
        untracked_bin = [p for p in server_only_files if _is_binary_path(p)]
        compared_bin = sorted({n for n in cands if _is_binary_path(n)})
        return {
            "git": {"head": head_hint[:12], "branch": branch, "clean": not dirty_paths,
                    "dirty_count": len(dirty_paths), "dirty_files": dirty_paths[:30],
                    **({"dirty_not_shown": f"{len(dirty_paths) - 30} more"} if len(dirty_paths) > 30 else {})},
            "recent_commits": recent,
            "live_tag": live_tag,
            "server": server_info,
            "panel_activity": act,
            "untracked_packs": untracked_packs,
            "skipped_ignored": skipped_list[:30],
            "skipped_binary": skipped_bin[:30],
            "untracked_binary": untracked_bin[:30],
            "binary_compared": compared_bin[:30],
            "protocol": [
                "Use whichever available route is best for the job (panel key, saved SFTP, direct address, or --test); on a shared server inspect/sync the live server first and ask before overwriting or assuming — your local copy is not automatically authoritative.",
                "Before editing: read STATE/PLAN/owner notes and this awareness pass; check git status, recent commits, live tag vs HEAD, server state, panel activity since the cursor, and ignored/binary assets.",
                "Live database/editor values override config files and some editors write files at runtime; never overwrite another developer's concurrent edits.",
                "Ask before upload, restart, console or database changes; after work report what ran, what was simulated and what is local vs live, then update state.",
            ],
        }

    sftp_inventory_possible = bool(all_files and not inventory_known and not test_dir and cfg.get("target"))
    if not cands and not sftp_inventory_possible:
        remember([])
        cov = coverage_out()
        aw = awareness_out(0)
        out = {"ok": True, "mode": "sync", "since": since,
               "scope": "all resource files" if all_files else f"files changed since {since}",
               "counts": {}, "note": "no resource files in this comparison",
               "prerequisites": prerequisites_out(), "coverage": cov,
               "awareness": aw,
               "skipped_ignored": aw["skipped_ignored"], "skipped_binary": aw["skipped_binary"],
               "dirty_files": aw["git"]["dirty_files"],
               "recommend": "Run the live shared-server awareness pass first (server sync --all --dry-run) and read awareness, prerequisites and coverage.",
               **({"warning": cov["warning"]} if cov.get("warning") else {}),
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
    panel_file_cfg = panel_settings if (panel_settings and panel_settings.get("key")) else None
    if all_files and not test_dir and panel_cfg is not None and panel_inventory_error:
        panel_full_ready = False
    if panel_file_cfg is not None and not test_dir:
        try:
            if all_files and activity_mode != "incremental" and panel_inventory_error:
                raise panel.PanelError(f"files/list failed: {panel_inventory_error}")
            remote = _panel_files(cands, panel_file_cfg, far, download_map)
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
                cov = coverage_out() if all_files else {}
                return {"ok": False, "mode": "sync", "since": since,
                        "error": "server sync needs a panel key that can list and download files, or an SFTP target"
                                 + (f" (panel file read failed: {file_fallback})" if file_fallback else ""),
                        "fix": "save a panel key with fivemforge server connect --panel https://<panel>/server/<id>/activity --panel-key-prompt --base /resources, or save an SFTP target with fivemforge server connect user@host --base /resources",
                        "prerequisites": prerequisites_out(),
                        **({"coverage": cov} if all_files else {}),
                        **({"activity": activity_out(0)} if panel_cfg is not None else {}),
                        "exit": 1}
            cmd, kw = [push._find_sftp(), "-P", str(int(cfg["port"])), "-o", "ServerAliveInterval=30", cfg["target"]], {}
        fetched = False
        try:
            run = push.Session(cmd, **kw)
            try:
                run.do([f'lcd "{stage.as_posix()}"'], 300)
                if all_files and not inventory_known and hasattr(run, "capture"):
                    try:
                        inv_raw = _sftp_inventory(run, clean_base)
                        inv_rels: list[str] = []
                        for raw_path in inv_raw:
                            rel = _to_repo_rel(raw_path, clean_base, ch.root)
                            if rel and _under_root(rel, ch.root) and rel not in inv_rels:
                                inv_rels.append(rel)
                        inventory_source = "sftp"
                        inventory_known = True
                        inventory_server_files = len(inv_rels)
                        server_only_files = sorted(r for r in inv_rels if r not in tracked_root_set)
                        untracked_packs = sorted({_pack_of(r, ch.root) for r in server_only_files})
                        untracked_pack_counts = {p: sum(1 for r in server_only_files if _pack_of(r, ch.root) == p)
                                                 for p in untracked_packs}
                        if include_untracked:
                            include_list = [r for r in server_only_files if r not in odd_set]
                            for rel in include_list:
                                if rel not in cands:
                                    cands.append(rel)
                                    inside[rel] = rel.removeprefix(ch.root).lstrip("/")
                                    far[rel] = f"{clean_base}/{inside[rel]}".replace("//", "/") if clean_base else inside[rel]
                                    working[rel] = (repo / rel).read_bytes() if (repo / rel).is_file() else None
                                    ours[rel] = working[rel]
                            included_untracked = include_list
                            skipped_changes = [r for r in server_only_files if r not in include_list]
                        else:
                            skipped_changes = list(server_only_files)
                    except ForgeError as e:
                        panel_inventory_error = str(e)
                        inventory_source = "sftp-error"
                        inventory_known = False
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
                    "fix": "check --base, the account's read rights and the connection", "sftp_said": strange[:5],
                    "prerequisites": prerequisites_out(),
                    **({"coverage": coverage_out()} if all_files else {}),
                    "exit": 1}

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
                if n not in tracked_set and before is None:
                    server_changed.append(n)
                else:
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
    gone = [n for n in missing_on_server if ours[n] is not None]
    remember([*conflicts, *gone] if apply else [*server_changed, *merged_clean, *conflicts, *gone])
    most = None if full else 40
    cov = coverage_out()
    aw = awareness_out(len(cands))
    out: dict = {
        "ok": not conflicts,
        "mode": "sync",
        "since": since,
        "scope": "all resource files" if all_files else f"files changed since {since}",
        "base": clean_base,
        "counts": counts,
        "file_source": file_source,
        "prerequisites": prerequisites_out(),
        "coverage": cov,
        "awareness": aw,
        "skipped_ignored": aw["skipped_ignored"], "skipped_binary": aw["skipped_binary"],
        "dirty_files": aw["git"]["dirty_files"],
        "recommend": "Run the live shared-server awareness pass first (server sync --all --dry-run) and read awareness, prerequisites and coverage.",
        **({"warning": cov["warning"]} if cov.get("warning") else {}),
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
        if conflicts or server_changed or merged_clean:
            out["next"] = again("--apply")
        elif local_changed or only_local:
            out["next"] = f"fivemforge server push --since {since}"
        else:
            out["next"] = "nothing to sync"
    if conflicts:
        out["exit"] = 1
    if not apply and (server_changed or merged_clean or conflicts):
        out["note"] = "dry run: nothing written; --apply writes server changes and clean merges into the work copy" + (
            ", conflicts get markers and a copy of the server's file" if conflicts else "")
    return out
