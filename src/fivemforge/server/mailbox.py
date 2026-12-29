"""Hosted SFTP file-mailbox client for `fivemforge server mailbox`.

Drives a hosted FiveM server through its SFTP login with no open port. The server runs
the dependency-free `forge-mailbox` resource, polling `request.json` every 250 ms and
writing `answer.json`. This module keeps one SFTP session open, confirms every batch
via `push.Session`'s sentinel `get`, guards live reloads against foreign edits and
protected resources, and rolls back automatically on reload errors.
"""
from __future__ import annotations

import base64
import json
import math
import os
import re
import secrets
import shutil
import tempfile
import time
from pathlib import Path
from urllib.parse import unquote

from .. import pictures
from .. import survey as sv
from ..resources import find_resources
from ..util import NO_WINDOW, PKG, ForgeError, dumps, read_text, shell_word, write_bytes, write_text
from . import changes, push, quote

DEFAULT_NAME = "forge-mailbox"
SOURCE = PKG / "live" / DEFAULT_NAME
MARKER = ".forge-mailbox"
PROTECTED = frozenset({
    "oxmysql", "mysql-async", "ghmattimysql", "es_extended", "qb-core", "qbx_core",
    "ox_core", "nd_core", "core", "vrp", "ox_lib",
})
STREAMED_EXTS = frozenset({
    ".ydr", ".ydd", ".yft", ".ytd", ".ybn", ".ymap", ".ytyp", ".ymt", ".ycd", ".ypt", ".awc", ".rel", ".ymf",
})
_APPEARANCE_ROLES = frozenset({"appearance", "characters"})
_APPEARANCE_RE = re.compile(r"(?:cloth|appear|skin|multichar|char(?:acter)?[-_]?creat)", re.IGNORECASE)


def reload_group(repo: Path | None, targets: list[str], bridge: str) -> tuple[list[str], list[str], list[str]]:
    """All profile dependents and restrictions, even when a restricted resource is several hops away."""
    settings = changes.profile(repo) if repo else {}
    deps = changes.co_dependents_for(repo, targets, settings=settings) if repo else []
    whole = {s.lower() for s in settings.get("full_restart_resources", ())}
    protected = PROTECTED | {bridge.lower()}
    group = [*targets, *deps]
    return deps, [r for r in group if r.lower() in whole], [r for r in group if r.lower() in protected]


def live_rules(ch: changes.Changes, *, bridge: str = DEFAULT_NAME, undo: bool = False) -> dict:
    """One local decision for deploy-plan, a mailbox preview, compare and the real upload."""
    files = [n for n in ch.files if not (undo and n in ch.new)]
    targets = sorted({ch.resource[f] for f in (*files, *ch.deleted)})
    deps, whole, protected = reload_group(ch.repo, targets, bridge)
    streamed = [n for n in files if Path(n).suffix.lower() in STREAMED_EXTS]
    refresh = bool(streamed) or any(n in ch.new or n.rsplit("/", 1)[-1] in changes.MANIFESTS for n in files)
    spaced = _spaced_in_repo(ch.repo)
    odd = [n for n in files if re.search(r'["\\\x00-\x1f]', n)]
    blockers = []
    if whole:
        blockers.append(f"full_restart_resources: {', '.join(whole)}")
    if protected:
        blockers.append(f"protected resources: {', '.join(protected)}")
    if ch.deleted:
        blockers.append(f"{len(ch.deleted)} deleted file(s) need manual removal")
    if odd:
        blockers.append(f"{len(odd)} unsupported file name(s) need renaming")
    return {"files": files, "targets": targets, "deps": deps, "streamed": streamed, "spaced": spaced,
            "refresh": refresh, "empty": bool(streamed or refresh and spaced), "whole": whole, "protected": protected,
            "odd": odd, "blockers": blockers}


def compact(result: dict, full: bool) -> dict:
    """Bound only display lists. Planning and verification always use every file."""
    if full or len(dumps(result).encode()) <= 7700:
        return result
    out = dict(result)
    counts = {}
    while len(dumps(out).encode()) > 7200:
        rows = [(len(dumps(v).encode()), k) for k, v in out.items() if isinstance(v, list) and len(v) > 1]
        if not rows:
            break
        key = max(rows)[1]
        counts.setdefault(key, len(out[key]))
        out[key] = out[key][:len(out[key]) // 2]
    return {**out, "list_totals": counts, "more": "use --full for all paths"}


def _spaced_in_repo(repo: Path) -> list[str]:
    root = repo / "resources" if (repo / "resources").is_dir() else repo
    found = find_resources(root)
    return sorted({r.name for r in found if any(c.isspace() for c in r.name)})


def _public(plan: dict) -> dict:
    return {k: v for k, v in plan.items() if k not in ("all_files", "far", "ch")}


def _reload_ok(answer: dict) -> bool:
    result = answer.get("result") or {}
    return bool(answer.get("ok") and isinstance(result, dict) and result.get("ok", True)
                and not result.get("errors") and not result.get("not_started"))


def _check_revision(plan: dict, expected: str | None) -> None:
    if expected is not None and (not isinstance(expected, str) or expected.lower() != plan["to_commit"]):
        raise ForgeError("HEAD differs from --if-head. Nothing uploaded.",
                         "review the new comparison and use its full to_commit only if those changes are intended",
                         next=f"fivemforge server deploy-plan {shell_word(plan['ch'].repo)} --since {shell_word(plan['since'])}")


def _merge_spaced(local_names: list[str], remote_names: list[str] | None) -> list[str]:
    by_low: dict[str, str] = {}
    for raw in (*local_names, *(unquote(str(n)) for n in (remote_names or ()))):
        clean = raw.strip()
        if clean and any(c.isspace() for c in clean):
            by_low.setdefault(clean.lower(), raw)
    return sorted(by_low.values(), key=str.lower)


def _appearance_resources(resources: list[str]) -> list[str]:
    return [r for r in resources if sv.ROLE.get(r.lower()) in _APPEARANCE_ROLES or _APPEARANCE_RE.search(r)]


def _norm_base(base: str, test_dir: str | None) -> str:
    if not base:
        raise ForgeError("server mailbox needs --base <remote resources folder>", "for example --base /resources or --base resources")
    clean = re.sub(r"/{2,}", "/", base.replace("\\", "/")).rstrip("/") or "/"
    if re.match(r"[A-Za-z]:/", clean):
        raise ForgeError(
            f"--base {clean} is a folder of this PC",
            "Git Bash turns /resources into a Windows path: write --base //resources or --base resources",
        )
    if re.search(r'["\x00-\x1f]', clean):
        raise ForgeError("invalid characters in --base", "name the SFTP resources folder on one line without embedded quotes")
    if ".." in clean.split("/"):
        raise ForgeError("--base must not hold ..", "name the folder as the SFTP program shows it")
    return clean.lstrip("/") if test_dir else clean


def _norm_bridge(bridge: str | None, base: str, test_dir: str | None) -> tuple[str, str]:
    """Return (remote_bridge_path, bridge_resource_name)."""
    raw = bridge or f"{base}/{DEFAULT_NAME}"
    clean = re.sub(r"/{2,}", "/", raw.replace("\\", "/")).rstrip("/")
    if re.search(r'["\x00-\x1f]', clean) or re.match(r"[A-Za-z]:/", clean):
        raise ForgeError("invalid --bridge path", "use a remote path without embedded quotes or line breaks")
    if ".." in clean.split("/"):
        raise ForgeError("--bridge must not hold ..", "name the remote folder of the forge-mailbox resource")
    if test_dir:
        clean = clean.lstrip("/")
    name = clean.rsplit("/", 1)[-1] or DEFAULT_NAME
    return clean, name


def init_resource(out_dir: str | Path, *, name: str = DEFAULT_NAME, force: bool = False) -> dict:
    """Copy the dependency-free `forge-mailbox` resource into `out_dir / name`."""
    if not re.fullmatch(r"[A-Za-z0-9_-]{2,64}", name):
        raise ForgeError(f"invalid resource name {name!r}", "use letters, digits, - or _")
    dest = Path(out_dir).resolve() / name
    if dest.exists():
        if not (dest / MARKER).is_file() and not force:
            raise ForgeError(f"{dest} already exists and was not made by the forge", "choose another folder or pass --force")
        shutil.rmtree(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(SOURCE, dest)
    return {
        "installed": str(dest),
        "resource": name,
        "server_cfg": [
            f"add_ace resource.{name} command.refresh allow",
            f"ensure {name}",
        ],
        "notes": [
            "Upload this folder into your hosted server's resources/ directory.",
            "Optional: set `forge_mailbox_staff_ace \"group.admin\"` to control who may receive client Lua or screenshot requests.",
        ],
        "next": f"fivemforge server mailbox status <user@host> --base /resources --bridge /resources/{name}",
    }


def _open_session(target: str, *, port: int = 22, test_dir: str | None = None, repo: Path | None = None) -> push.Session:
    if test_dir:
        there = Path(test_dir).resolve()
        if repo and (there == repo or repo in there.parents or there in repo.parents):
            raise ForgeError("refusing --test folder equal to, inside, or parent of the repository", "use a separate temp folder outside the project")
        if not there.is_dir():
            raise ForgeError(f"test folder {there} does not exist", "create the folder with resources/ inside it")
        srv, env = push._find_sftp_server()
        return push.Session([push._find_sftp(), "-D", srv], cwd=str(there), env=env, creationflags=NO_WINDOW)
    if not target or target.startswith("-") or re.search(r"\s", target):
        raise ForgeError("server mailbox needs <user@host> (or --test <folder>)", "fivemforge server mailbox status user@host --base /resources")
    return push.Session([push._find_sftp(), "-P", str(int(port)), "-o", "ServerAliveInterval=30", target])


class MailboxSession:
    """One persistent SFTP session speaking request.json / answer.json with `forge-mailbox`."""

    def __init__(self, target: str = "", *, base: str = "resources", bridge: str | None = None, port: int = 22,
                 test_dir: str | None = None, repo: Path | None = None, poll_s: float = 0.25):
        self.base = _norm_base(base, test_dir)
        self.bridge_path, self.bridge_name = _norm_bridge(bridge, self.base, test_dir)
        self.test_dir = test_dir
        self.poll_s = max(0.02, float(poll_s))
        self.stage = Path(tempfile.mkdtemp(prefix="forge-mbox-"))
        try:
            self.session = _open_session(target, port=port, test_dir=test_dir, repo=repo)
            self.session.do([f'lcd "{self.stage.as_posix()}"'], 300)
        except BaseException:
            if hasattr(self, "session"):
                self.session.close()
            shutil.rmtree(self.stage, ignore_errors=True)
            raise
        self._seq = 0

    def close(self) -> None:
        try:
            self.session.close()
        finally:
            shutil.rmtree(self.stage, ignore_errors=True)

    def __enter__(self):
        return self

    def __exit__(self, *_) -> None:
        self.close()

    def _next_id(self) -> str:
        self._seq += 1
        return f"req-{int(time.time() * 1000)}-{self._seq}-{secrets.token_hex(4)}"

    def _fetch_bytes(self, remote_path: str, local_name: str, patience: float = 120.0) -> tuple[bytes | None, list[str]]:
        dest = self.stage / local_name
        if dest.exists():
            dest.unlink()
        said = self.session.do([f"get {push._pattern(remote_path)} {local_name}"], patience)
        return (dest.read_bytes() if dest.is_file() else None), said

    def _fetch_many(self, far_map: dict[str, str], prefix: str, patience: float = 180.0) -> tuple[dict[str, bytes | None], list[str]]:
        """Batch-fetch multiple remote files in a single SFTP round-trip."""
        files = list(far_map)
        if not files:
            return {}, []
        for i in range(len(files)):
            dest = self.stage / f"{prefix}{i:05d}"
            if dest.exists():
                dest.unlink()
        said = self.session.do([f"get {push._pattern(far_map[n])} {prefix}{i:05d}" for i, n in enumerate(files)], patience)
        return {
            n: (self.stage / f"{prefix}{i:05d}").read_bytes() if (self.stage / f"{prefix}{i:05d}").is_file() else None
            for i, n in enumerate(files)
        }, said

    def call(self, op: str, args: dict | None = None, timeout: float = 30.0) -> dict:
        req_id = self._next_id()
        req_local = f"req_{self._seq}.json"
        ans_local = f"ans_{self._seq}.json"
        payload = json.dumps({"id": req_id, "op": op, "args": args or {}}, ensure_ascii=False)
        (self.stage / req_local).write_text(payload, encoding="utf-8", newline="\n")
        remote_req = f"{self.bridge_path}/request.json"
        remote_ans = f"{self.bridge_path}/answer.json"
        said = self.session.do([f'put {req_local} "{remote_req}"'], 120.0)
        strange = [x for x in said if not push.ABSENT.search(x)]
        if strange:
            raise ForgeError(
                f"could not upload request to {remote_req}: {' '.join(strange[-3:])[:240]}",
                "check --bridge and that the SFTP account can write inside the forge-mailbox folder",
            )
        deadline = time.monotonic() + timeout
        while True:
            raw, _ = self._fetch_bytes(remote_ans, ans_local, 120.0)
            if raw:
                try:
                    data = json.loads(raw.decode("utf-8", "replace"))
                except ValueError:
                    data = None
                if isinstance(data, dict) and data.get("id") == req_id:
                    return data
            if time.monotonic() >= deadline:
                raise ForgeError(
                    f"no answer from {self.bridge_name} for {op!r} within {timeout:.0f} s",
                    f"verify `ensure {self.bridge_name}` is running and --bridge points to its folder",
                )
            time.sleep(self.poll_s)

    def _upload_and_verify(self, far: dict[str, str], want: dict[str, bytes], before: dict[str, bytes | None]) -> list[str]:
        files = list(far)
        known = {str(Path(far[n]).parent.as_posix()) for n in files if before.get(n) is not None}
        folders: list[str] = []
        for n in files:
            if before.get(n) is None:
                up = far[n].split("/")[:-1]
                deep = n.count("/")
                for f in ("/".join(up[:k]) for k in range(max(1, len(up) - deep + 1), len(up) + 1)):
                    if f not in folders and f not in known:
                        folders.append(f)
        for i, n in enumerate(files):
            (self.stage / f"put{i:05d}").write_bytes(want[n])
        cmds = [*(f'mkdir "{f}"' for f in sorted(folders, key=lambda f: f.count("/"))),
                *(f'put put{i:05d} "{far[n]}"' for i, n in enumerate(files))]
        patience = 180 + sum(map(len, want.values())) / push.SLOWEST
        self.session.do(cmds, patience)
        after, _ = self._fetch_many(far, "after", patience)
        return [n for n in files if after.get(n) != want[n]]

    def client_shot(self, player: int | None, out: str | Path, *, width: int = 1280, force: bool = False,
                    timeout: float = 30.0) -> dict:
        if not out:
            raise ForgeError("server mailbox client-shot needs --out <picture.jpg|png>", "fivemforge server mailbox client-shot user@host 1 --out shot.jpg --base /resources")
        path = pictures.claim(Path(out).resolve(), force)
        if path.suffix.lower() not in (".jpg", ".jpeg", ".png"):
            raise ForgeError(f"{path.name}: a picture must end in .jpg, .jpeg or .png", f"--out {path.stem}.png")
        ans = self.call(
            "client_shot",
            {"player": player, "width": min(max(320, int(width)), 3840), "png": path.suffix.lower() == ".png", "quality": 0.85},
            timeout=timeout,
        )
        if not ans.get("ok"):
            return {"ok": False, "error": ans.get("error") or "client screenshot failed", "exit": 1}
        r = ans.get("result") or {}
        head, _, data = str(r.get("image") or "").partition(",")
        try:
            raw = base64.b64decode(data or head)
        except ValueError as e:
            raise ForgeError(f"invalid screenshot data: {e}", "retry client-shot or lower --width") from e
        if raw[:3] != b"\xff\xd8\xff" and raw[:8] != b"\x89PNG\r\n\x1a\n":
            raise ForgeError(f"client sent no valid JPEG/PNG image ({head[:40]})", "check that the resource UI page is running")
        write_bytes(path, pictures.signed(raw))
        return {
            "ok": True,
            "file": str(path),
            "width": r.get("width"),
            "height": r.get("height"),
            "bytes": len(raw),
            "player": player,
            "pos": r.get("pos"),
            "shows": "the game itself; NUI pages, HUDs and menus are not in it",
            "next": f"look at {quote(path)}",
        }

    def reload_resources(self, resources: list[str], *, repo_dir: str | Path | None = None, refresh: bool = False,
                         dependents: list[str] | None = None,
                         wait_ms: int = 6000, force: bool = False, timeout: float = 45.0) -> dict:
        if not resources:
            raise ForgeError("server mailbox reload needs at least one resource name", "fivemforge server mailbox reload user@host shop --base /resources")
        repo = Path(repo_dir).resolve() if repo_dir else None
        if repo and not repo.is_dir():
            raise ForgeError(f"no such folder {repo}", "point --server at the project with .fivemforge.json")
        extra = [n for n in dict.fromkeys(dependents or []) if n not in resources]
        inferred, whole, protected = reload_group(repo, resources + extra, self.bridge_name)
        co_deps = extra + inferred
        if whole or protected:
            raise ForgeError(
                f"refusing live reload of protected/full-restart resource(s): {', '.join(whole + protected)}",
                "plan a stopped-server update of the group",
                next="fivemforge guide existing-server",
            )
        spaced_local = _spaced_in_repo(repo) if repo and refresh else []
        spaced = []
        if refresh and not force:
            st_ans = self.call("status", {}, timeout=timeout)
            st = st_ans.get("result") or {}
            if not st_ans.get("ok") or not isinstance(st, dict) or type(st.get("players")) is not int or st["players"] < 0:
                return {"ok": False, "error": st_ans.get("error") or "could not query player count before refresh", "exit": 1,
                        "fix": "check mailbox status", "next": "fivemforge capabilities server mailbox status"}
            spaced = _merge_spaced(spaced_local, st.get("spaced_resources"))
            players = st["players"]
            if spaced and players > 0:
                return {
                    "ok": False,
                    "players": players,
                    "spaced_resources": spaced,
                    "error": (
                        f"reload skipped: refresh drops space-named resource(s) ({', '.join(spaced[:8])}) "
                        f"while {players} player(s) are online"
                    ),
                    "fix": "wait until 0 players are online, run without --refresh for edit-only changes, or pass --force",
                    "exit": 1,
                }
        payload: dict = {"resources": list(resources), "wait_ms": wait_ms, "refresh": bool(refresh)}
        if spaced:
            payload["require_empty"] = True
        if co_deps:
            payload["dependents"] = co_deps
        ans = self.call("reload", payload, timeout=timeout)
        return {**ans, **({"co_dependents": co_deps} if co_deps else {})}

    def _inspect_delta(self, plan: dict, undo: bool) -> tuple[dict, dict, dict]:
        """Check just the paths in this update, using the two commits recorded in the plan."""
        ch = plan["ch"]
        files = plan["all_files"]
        new = changes.blobs(ch.repo, ch.head_commit, files)
        old = changes.blobs(ch.repo, ch.base_commit, [n for n in files if n not in ch.new])
        want = old if undo else new
        before, said = self._fetch_many(plan["far"], "before", 180 + sum(map(len, want.values())) / push.SLOWEST)
        strange = [x for x in said if not push.ABSENT.search(x)]
        groups: dict[str, list] = {"matching": [], "pending": [], "foreign_changes": [], "not_on_the_server": []}
        for n in files:
            if before[n] == want[n]:
                group = "matching"
            elif before[n] is None and n in old:
                group = "not_on_the_server"
            elif before[n] not in (old.get(n), new[n]):
                group = "foreign_changes"
            else:
                group = "pending"
            groups[group].append(n)
        out = {"counts": {k: len(v) for k, v in groups.items()}, **{k: v for k, v in groups.items() if v}}
        if strange:
            out.update(error="could not verify every file over SFTP", fix="check the resources path and read permissions",
                       read_errors=len(strange))
        elif groups["foreign_changes"]:
            out.update(error="files on the server were changed there",
                       fix="run fivemforge server sync --apply to bring those changes into the git copy, then compare again")
        elif groups["not_on_the_server"]:
            out.update(error="files expected on the server are missing", fix="check --base and --since before sending any files")
        return out, before, want

    def compare(self, repo_dir: str | Path, *, since: str = "live", undo: bool = False, full: bool = False) -> dict:
        """SFTP get only. The mailbox does not have to be installed or even running."""
        repo = Path(repo_dir).resolve()
        plan = plan_push(repo, base=self.base, bridge_name=self.bridge_name, since=since, undo=undo, full=full, compare=True)
        diff, _, _ = self._inspect_delta(plan, undo)
        out = _public(plan)
        out.pop("files", None)
        out.update(diff, mode="mailbox-compare", direction="undo" if undo else "push", read_only=True,
                   scope="Only the committed paths in this update. No scan of unrelated files or running state.")
        if "error" in diff:
            out.update(ok=False, exit=1)
        out["next"] = f"fivemforge server deploy-plan {shell_word(repo)} --since {shell_word(since)}"
        return compact(out, full)

    def _recover(self, far: dict, before: dict, want: dict, reload_args: dict | None, timeout: float) -> dict:
        """Put back observed bytes only where the current file still matches our write. Never delete a new file."""
        recovery = {"rolled_back": False, "files_restored": False}
        try:
            now, said = self._fetch_many(far, "recover", 180 + sum(map(len, want.values())) / push.SLOWEST)
            if any(not push.ABSENT.search(x) for x in said):
                return {**recovery, "recovery_needed": list(far), "recovery_error": "could not read files before recovery"}
            restore, unresolved = {}, []
            for name in far:
                if now[name] == before[name]:
                    continue
                if before[name] is not None and now[name] == want[name]:
                    restore[name] = before[name]
                else:
                    unresolved.append(name)
            if restore:
                wrong = self._upload_and_verify({n: far[n] for n in restore}, restore, now)
                recovery["restored"] = len(restore) - len(wrong)
                if wrong:
                    recovery["rollback_mismatched"] = wrong
                    unresolved.extend(wrong)
            if unresolved:
                return {**recovery, "recovery_needed": unresolved}
            recovery["files_restored"] = True
            if reload_args is not None:
                answer = self.call("reload", reload_args, timeout=timeout)
                recovery["rollback_reload"] = answer
                if not _reload_ok(answer):
                    return recovery
            recovery["rolled_back"] = True
        except (ForgeError, OSError) as e:
            recovery["recovery_error"] = str(e)[:220]
            if not recovery["files_restored"]:
                recovery["recovery_needed"] = list(far)
        return recovery

    def push_live(self, repo_dir: str | Path, *, since: str = "live", undo: bool = False, force: bool = False,
                  wait_ms: int = 6000, timeout: float = 45.0, full: bool = False, _plan: dict | None = None,
                  if_head: str | None = None) -> dict:
        repo = Path(repo_dir).resolve()
        plan = _plan or plan_push(repo, base=self.base, bridge_name=self.bridge_name, since=since, undo=undo, full=full)
        _check_revision(plan, if_head)
        files = plan["all_files"]
        out = _public(plan)
        if not files:
            return compact({**out, "uploaded": 0, "note": "nothing to upload"}, full)
        next_cmd = f"fivemforge server deploy-plan {shell_word(repo)} --since {shell_word(since)}"
        failed = {**out, "ok": False, "uploaded": 0, "exit": 1, "next": next_cmd}
        refresh = plan["needs_refresh"]
        streamed = bool(plan.get("streamed_files"))
        spaced = []
        bridge_guard = False
        if refresh:
            response = self.call("status", {}, timeout=timeout)
            st = response.get("result") or {}
            players = st.get("players") if isinstance(st, dict) else None
            if not response.get("ok") or type(players) is not int or players < 0:
                return compact({**failed, "error": "NOTHING UPLOADED: player count unavailable",
                                "fix": "check forge-mailbox status before refreshing resources"}, full)
            if st.get("can_refresh") is False:
                return compact({**failed, "error": "NOTHING UPLOADED: bridge cannot refresh",
                                "fix": f"check add_ace resource.{self.bridge_name} command.refresh allow in server.cfg"}, full)
            bridge_guard = st.get("empty_guard") is True
            spaced = _merge_spaced(plan.get("spaced_resources", []), st.get("spaced_resources"))
            if spaced:
                out.update(spaced_resources=spaced, needs_empty_server=True)
            if players and (streamed or (spaced and not force)):
                reason = ("streamed assets require an empty server" if streamed else
                          f"refresh drops space-named resources ({', '.join(spaced[:8])})")
                return compact({**failed, "players": players, "error": f"NOTHING UPLOADED: {reason}",
                                **({"spaced_resources": spaced} if spaced else {}), "needs_empty_server": True,
                                "fix": "wait until 0 players are online or schedule a stopped-server update"}, full)
        diff, before, want = self._inspect_delta(plan, undo)
        if "error" in diff and (not force or diff.get("read_errors")):
            return compact({**failed, **diff, "error": "NOTHING UPLOADED: " + diff["error"]}, full)
        # A file already at the desired revision does not need another upload. The request still
        # reloads the whole group because matching bytes cannot tell which version is running.
        far = {n: plan["far"][n] for n in files if before[n] != want[n]}
        if len(far) != len(files):
            out["already_matching"] = len(files) - len(far)
        reload_args = {"resources": plan["resources"], "wait_ms": wait_ms, "refresh": refresh}
        if streamed or (refresh and spaced and not force):
            reload_args["require_empty"] = True
        if plan.get("co_dependents"):
            reload_args["dependents"] = plan["co_dependents"]
        written = {n: want[n] for n in far}

        def failure(error, recovery, **info):
            fix = ("the previous files and state were restored. Check the error before retrying" if recovery["rolled_back"]
                   else "inspect the reported paths and running resources before retrying. New files are left in place")
            return compact({**failed, **out, **info, **recovery, "ok": False, "error": error, "fix": fix}, full)

        try:
            wrong = self._upload_and_verify(far, written, before) if far else []
        except (ForgeError, OSError) as e:
            return failure(f"transfer interrupted: {str(e)[:240]}", self._recover(far, before, written, None, timeout),
                           uploaded=None, transfer_state="unknown")
        if wrong:
            return failure("read-back mismatch after upload; reload skipped", self._recover(far, before, written, None, timeout),
                           uploaded=len(far) - len(wrong), mismatched=wrong)
        # Older bridges do not recheck occupancy themselves. Keep them useful with one last status query.
        if reload_args.get("require_empty") and not bridge_guard:
            try:
                late = self.call("status", {}, timeout=timeout)
                details = late.get("result")
                count = details.get("players") if isinstance(details, dict) and late.get("ok") else None
            except (ForgeError, OSError):
                count = None
            if type(count) is not int or count != 0:
                return failure("empty server no longer confirmed. Reload skipped", self._recover(far, before, written, None, timeout),
                               uploaded=len(far))
        try:
            answer = self.call("reload", reload_args, timeout=timeout)
        except (ForgeError, OSError) as e:
            # A timeout leaves the server-side operation in flight. Do not race it with a second reload.
            return failure(f"reload unconfirmed: {str(e)[:240]}", {"rolled_back": False, "running_state": "unknown"},
                           uploaded=len(far), verified=f"{len(files)} of {len(files)} files match")
        if _reload_ok(answer):
            return compact({**out, "uploaded": len(far), "verified": f"{len(files)} of {len(files)} files match",
                            "reload": answer.get("result")}, full)
        skipped = (answer.get("result") or {}).get("skipped") if isinstance(answer.get("result"), dict) else False
        recovery = self._recover(far, before, written, None if skipped else reload_args, timeout)
        return failure(answer.get("error") or "console reported errors after reload", recovery,
                       uploaded=len(far), reload=answer.get("result"))

    def serve_queue(self, queue_dir: str | Path, *, max_jobs: int = 0, idle_timeout: float = 0.0,
                    repo_dir: str | Path | None = None, poll_s: float = 0.1) -> dict:
        """Process JSON job files dropped into `<queue_dir>/in/` over this single SFTP session."""
        qroot = Path(queue_dir).resolve()
        inbox, outbox = qroot / "in", qroot / "out"
        inbox.mkdir(parents=True, exist_ok=True)
        outbox.mkdir(parents=True, exist_ok=True)
        lock_path = qroot / "busy.lock"
        lease = f"pid={os.getpid()} started={int(time.time())} session={secrets.token_hex(12)}"
        try:
            fd = os.open(lock_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                fh.write(lease + "\n")
        except FileExistsError as e:
            raise ForgeError(
                f"queue {qroot} is busy (busy.lock exists)",
                "wait for the active mailbox session to finish, or remove a stale busy.lock",
            ) from e
        stop_file = qroot / "stop"
        done = 0
        last_work = time.monotonic()
        try:
            while True:
                if stop_file.is_file():
                    break
                jobs = sorted(p for p in inbox.glob("*.json") if p.is_file() and not p.is_symlink())
                if jobs:
                    job_file = jobs[0]
                    last_work = time.monotonic()
                    # Claim once before starting any work. A crashed session must not replay an old push.
                    active = job_file.with_suffix(".running")
                    if active.exists():
                        raise ForgeError("a previous job with this name is unconfirmed", f"inspect {active} before reusing the job name")
                    job_file.replace(active)
                    try:
                        job = json.loads(read_text(active))
                        if not isinstance(job, dict):
                            raise TypeError("each job must be a JSON object")
                        if not isinstance(job.get("args", {}), dict):
                            raise TypeError("args must be a JSON object")
                        if any(type(job[k]) is not bool for k in ("force", "undo", "full", "dry_run") if k in job):
                            raise ValueError("force, undo, full and dry_run take JSON booleans")
                        if job.get("id") and not re.fullmatch(r"[\w.-]{1,128}", str(job["id"])):
                            raise ValueError("use a short job id with letters, numbers, dots, dashes or underscores")
                        if job.get("lease", lease) != lease:
                            raise ValueError("job belongs to a different session")
                        if "expires" in job and (not math.isfinite(float(job["expires"])) or time.time() >= float(job["expires"])):
                            raise ValueError("job expired before execution")
                        if "timeout" in job and (not math.isfinite(float(job["timeout"])) or float(job["timeout"]) <= 0):
                            raise ValueError("timeout must be a positive number of seconds")
                        if "refresh" in job.get("args", {}) and type(job["args"]["refresh"]) is not bool:
                            raise ValueError("refresh takes a JSON boolean")
                    except (OSError, ValueError, TypeError, OverflowError) as e:
                        job = {"id": job_file.stem, "op": "", "_bad": str(e)}
                    jid = str(job.get("id") or job_file.stem)
                    if job.get("_bad"):
                        result = {"id": jid, "ok": False, "error": f"invalid job JSON: {job['_bad']}"}
                    else:
                        op = str(job.get("op") or "")
                        try:
                            if op in ("push", "compare"):
                                target_repo = job.get("repo") or repo_dir
                                if not target_repo:
                                    raise ForgeError(f"{op} job needs repo path", "set 'repo' in the job JSON or pass --server")
                                opts = {"since": str(job.get("since") or "live"), "undo": bool(job.get("undo")), "full": bool(job.get("full"))}
                                if op == "compare":
                                    value = self.compare(target_repo, **opts)
                                elif job.get("dry_run"):
                                    value = push_live(target_repo, base=self.base, bridge=self.bridge_path, dry_run=True,
                                                      if_head=job.get("if_head"), **opts)
                                else:
                                    value = self.push_live(target_repo, **opts, force=bool(job.get("force")), if_head=job.get("if_head"),
                                                           wait_ms=int(job.get("wait_ms", 6000)), timeout=float(job.get("timeout", 45)))
                                result = {"id": jid, **value}
                            elif job.get("dry_run"):
                                raise ForgeError("dry_run is only supported for push", "use compare for a read-only file check")
                            elif op == "reload":
                                args = job.get("args", {})
                                names = args.get("resources", [])
                                deps = args.get("dependents", [])
                                if not isinstance(names, list) or not isinstance(deps, list) or not all(isinstance(s, str) for s in names + deps):
                                    raise ForgeError("reload needs lists of resource names", "set args.resources to a list of names")
                                result = {"id": jid, **self.reload_resources(
                                    names, repo_dir=job.get("repo") or repo_dir, dependents=deps, refresh=bool(args.get("refresh", False)),
                                    wait_ms=int(args.get("wait_ms", 6000)), force=bool(job.get("force")), timeout=float(job.get("timeout", 45)),
                                )}
                            elif op in ("status", "players", "console", "lua", "sql", "convar", "client_lua", "client_shot"):
                                result = {"id": jid, **self.call(op, job.get("args") or {}, float(job.get("timeout") or 30.0))}
                            else:
                                result = {"id": jid, "ok": False, "error": f"unknown queue op {op!r}"}
                        except ForgeError as e:
                            result = {"id": jid, "ok": False, "error": str(e), "fix": e.fix}
                        except (ValueError, TypeError, OverflowError) as e:
                            result = {"id": jid, "ok": False, "error": f"invalid {op} arguments: {e}"}
                    result["job_id"] = jid
                    tmp = outbox / f".{jid}.tmp"
                    write_text(tmp, json.dumps(result, ensure_ascii=False, indent=1) + "\n")
                    tmp.replace(outbox / f"{jid}.json")
                    active.unlink(missing_ok=True)
                    done += 1
                    if max_jobs and done >= max_jobs:
                        break
                    continue
                if idle_timeout and (time.monotonic() - last_work) >= idle_timeout:
                    break
                time.sleep(poll_s)
        finally:
            lock_path.unlink(missing_ok=True)
        return {"ok": True, "processed": done, "queue": str(qroot)}


def plan_push(repo: Path, *, base: str, bridge_name: str, since: str = "live", undo: bool = False, full: bool = False,
              compare: bool = False) -> dict:
    """Validate and describe what a live mailbox push or undo would upload without opening SFTP."""
    if since == "working":
        raise ForgeError("server mailbox push uploads what is committed", "commit first, then --since live")
    ch = changes.read(repo, since)
    rules = live_rules(ch, bridge=bridge_name, undo=undo)
    odd = rules["odd"]
    if ch.deleted or odd:
        raise ForgeError(
            f"{len(ch.deleted) + len(odd)} files need a hand: deleted files and odd names cannot be pushed live",
            f"handle manually first: {', '.join([*ch.deleted, *odd][:10])}",
        )
    if rules["blockers"] and not compare:
        raise ForgeError(
            "refusing live reload of protected/full-restart resource(s): " + ", ".join(rules["blockers"])[:800],
            "plan a stopped-server update, including its co-dependents",
            next=f"fivemforge server deploy-plan {shell_word(repo)} --since {shell_word(since)}",
        )
    files = rules["files"]
    resources = rules["targets"]
    co_deps = rules["deps"]
    streamed = rules["streamed"]
    inside = {n: n.removeprefix(ch.root) for n in files}
    far = {n: f"{base}/{rel}".replace("//", "/") if base else rel for n, rel in inside.items()}
    known = [n for n in files if n not in ch.new]
    new = changes.blobs(repo, ch.head_commit, files)
    old = changes.blobs(repo, ch.base_commit, known)
    want = old if undo else new
    manifest = push.shown_manifest(push.batch_manifest(base, [(n, far[n], want[n]) for n in files]), None if full else 40)
    needs_refresh = rules["refresh"]
    needs_empty = rules["empty"]
    spaced_local = rules["spaced"]
    appearance = _appearance_resources(resources)
    warnings: list[str] = []
    if streamed:
        warnings.append(
            f"{len(streamed)} streamed asset file(s) require 0 players online to push live without a full server restart"
        )
    if needs_refresh and spaced_local:
        warnings.append(
            f"refresh drops space-named resource folder(s) ({', '.join(spaced_local[:8])}); "
            "push stops if players are online"
        )
    if appearance:
        warnings.append(
            f"before restarting clothing/character resource(s) ({', '.join(appearance)}), "
            "check for players still creating a character (no saved look yet) and wait"
        )
    if ch.uncommitted:
        warnings.append(f"{len(ch.uncommitted)} uncommitted resource file(s) excluded. Only committed bytes are compared or sent.")
    most = None if full else 40
    return {
        "ok": True,
        "mode": "mailbox-undo" if undo else "mailbox-push",
        "since": since,
        "from_commit": ch.base_commit,
        "to_commit": ch.head_commit,
        **({"live_push_blockers": rules["blockers"]} if rules["blockers"] else {}),
        **({"not_committed": ch.uncommitted[:most]} if ch.uncommitted else {}),
        **({"blocked_server_owned": ch.blocked[:most]} if ch.blocked else {}),
        "files": files[:most],
        "all_files": list(files),
        "far": far,
        "ch": ch,
        "resources": resources,
        "needs_refresh": needs_refresh,
        "needs_empty_server": needs_empty,
        **({"streamed_files": streamed[:most]} if streamed else {}),
        **({"co_dependents": co_deps} if co_deps else {}),
        **({"spaced_resources": spaced_local} if spaced_local else {}),
        **({"stays_on_the_server": sorted(ch.new)[:most]} if undo and ch.new else {}),
        **({"warnings": warnings} if warnings else {}),
        "manifest": manifest,
        "total": len(files),
    }


def push_live(repo_dir: str | Path, target: str = "", *, base: str = "", bridge: str | None = None, port: int = 22,
              since: str = "live", undo: bool = False, force: bool = False, dry_run: bool = False, test_dir: str | None = None,
              wait_ms: int = 6000, timeout: float = 45.0, full: bool = False, if_head: str | None = None) -> dict:
    repo = Path(repo_dir).resolve()
    clean_base = _norm_base(base, test_dir)
    _, bridge_name = _norm_bridge(bridge, clean_base, test_dir)
    plan = plan_push(repo, base=clean_base, bridge_name=bridge_name, since=since, undo=undo, full=full)
    _check_revision(plan, if_head)
    if dry_run or not plan["all_files"]:
        mode = {"dry_run": True} if dry_run else {"note": "nothing to upload"}
        return compact({**_public(plan), **mode, "uploaded": 0}, full)
    with MailboxSession(target, base=base, bridge=bridge, port=port, test_dir=test_dir, repo=repo) as mbox:
        return mbox.push_live(repo, since=since, undo=undo, force=force, wait_ms=wait_ms, timeout=timeout, full=full, _plan=plan)
