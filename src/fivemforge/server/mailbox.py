"""Hosted SFTP file-mailbox client for `fivemforge server mailbox`.

Drives a hosted FiveM server through its SFTP login with no open port. The server runs
the dependency-free `forge-mailbox` resource, polling `request.json` every 500 ms and
writing `answer.json`. This module keeps one SFTP session open, confirms every batch
via `push.Session`'s sentinel `get`, guards live reloads against foreign edits and
protected resources, and rolls back automatically on reload errors.
"""
from __future__ import annotations

import base64
import json
import os
import re
import secrets
import shutil
import tempfile
import time
from pathlib import Path
from urllib.parse import unquote

from .. import pictures, survey as sv
from ..resources import find_resources
from ..util import NO_WINDOW, PKG, ForgeError, clip, read_text, write_bytes, write_text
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
_APPEARANCE_RE = re.compile(r"(?:cloth|appear|skin|multichar|char(?:acter)?[-_]?creat)", re.I)


def _needs_refresh(ch: changes.Changes) -> bool:
    return bool(ch.new) or any(f.rsplit("/", 1)[-1] in changes.MANIFESTS for f in ch.files)


def _spaced_in_repo(repo: Path) -> list[str]:
    root = repo / "resources" if (repo / "resources").is_dir() else repo
    found = find_resources(root)
    return sorted({r.name for r in found if any(c.isspace() for c in r.name)})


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
    if ".." in clean.split("/"):
        raise ForgeError("--base must not hold ..", "name the folder as the SFTP program shows it")
    return clean.lstrip("/") if test_dir else clean


def _norm_bridge(bridge: str | None, base: str, test_dir: str | None) -> tuple[str, str]:
    """Return (remote_bridge_path, bridge_resource_name)."""
    raw = bridge or f"{base}/{DEFAULT_NAME}"
    clean = re.sub(r"/{2,}", "/", raw.replace("\\", "/")).rstrip("/")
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
        self.session = _open_session(target, port=port, test_dir=test_dir, repo=repo)
        self.session.do([f'lcd "{self.stage.as_posix()}"'], 300)
        self._seq = 0

    def close(self) -> None:
        try:
            self.session.close()
        finally:
            shutil.rmtree(self.stage, ignore_errors=True)

    def __enter__(self) -> MailboxSession:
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
                         wait_ms: int = 6000, force: bool = False, timeout: float = 45.0) -> dict:
        if not resources:
            raise ForgeError("server mailbox reload needs at least one resource name", "fivemforge server mailbox reload user@host shop --base /resources")
        blocked = [r for r in resources if r.lower() in PROTECTED or r.lower() == self.bridge_name.lower()]
        if blocked:
            raise ForgeError(
                f"refusing live reload of protected resource(s): {', '.join(blocked)}",
                "stop the server and update protected resources with `server push`",
            )
        co_deps: list[str] = []
        spaced_local: list[str] = []
        if repo_dir:
            repo = Path(repo_dir).resolve()
            if repo.is_dir():
                co_deps = changes.co_dependents_for(repo, resources)
                blocked_deps = [d for d in co_deps if d.lower() in PROTECTED or d.lower() == self.bridge_name.lower()]
                if blocked_deps:
                    raise ForgeError(
                        f"refusing live reload of protected co-dependent(s): {', '.join(blocked_deps)}",
                        "remove protected resources from co_dependents in .fivemforge.json",
                    )
                spaced_local = _spaced_in_repo(repo)
        if refresh and not force:
            st_ans = self.call("status", {}, timeout=timeout)
            if not st_ans.get("ok"):
                return {"ok": False, "error": st_ans.get("error") or "could not query status before refresh", "exit": 1}
            st = st_ans.get("result") or {}
            spaced = _merge_spaced(spaced_local, st.get("spaced_resources"))
            players = int(st.get("players") or 0)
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
        if co_deps:
            payload["dependents"] = co_deps
        ans = self.call("reload", payload, timeout=timeout)
        return {**ans, **({"co_dependents": co_deps} if co_deps else {})}

    def push_live(self, repo_dir: str | Path, *, since: str = "live", undo: bool = False, force: bool = False,
                  wait_ms: int = 6000, timeout: float = 45.0, full: bool = False) -> dict:
        repo = Path(repo_dir).resolve()
        plan = plan_push(repo, base=self.base, bridge_name=self.bridge_name, since=since, undo=undo, full=full)
        files = plan["all_files"]
        if not files:
            return {k: v for k, v in plan.items() if k != "all_files"} | {"note": "nothing to upload"}
        far = plan["far"]
        resources = plan["resources"]
        co_deps = list(plan.get("co_dependents") or [])
        ch = plan["ch"]
        needs_refresh = bool(plan["needs_refresh"])
        needs_empty = bool(plan["needs_empty_server"])
        streamed_files = list(plan.get("streamed_files") or [])
        spaced_local = list(plan.get("spaced_resources") or [])
        out = {k: v for k, v in plan.items() if k not in ("all_files", "far", "ch")}
        if needs_refresh or needs_empty:
            st_ans = self.call("status", {}, timeout=timeout)
            if not st_ans.get("ok"):
                return {
                    **out,
                    "ok": False,
                    "uploaded": 0,
                    "error": st_ans.get("error") or "could not query server status before refresh",
                    "fix": "check forge-mailbox is running before pushing new files, manifests or streamed assets",
                    "exit": 1,
                }
            st = st_ans.get("result") or {}
            spaced = _merge_spaced(spaced_local, st.get("spaced_resources"))
            players = int(st.get("players") or 0)
            if spaced:
                out["spaced_resources"] = spaced
            if streamed_files and players > 0 and not force:
                return {
                    **out,
                    "ok": False,
                    "uploaded": 0,
                    "players": players,
                    "streamed_files": streamed_files[:30],
                    "error": (
                        f"NOTHING UPLOADED: {len(streamed_files)} streamed asset file(s) cannot be reloaded live "
                        f"while {players} player(s) are online"
                    ),
                    "fix": "wait until 0 players are online, or stop the server and use `fivemforge server push`",
                    "exit": 1,
                }
            if needs_refresh and spaced and players > 0 and not force:
                shown = ", ".join(spaced[:8])
                return {
                    **out,
                    "ok": False,
                    "uploaded": 0,
                    "players": players,
                    "spaced_resources": spaced,
                    "error": (
                        f"NOTHING UPLOADED: refresh drops space-named resource(s) ({shown}) while "
                        f"{players} player(s) are online; a map that streams again can crash nearby players"
                    ),
                    "fix": "wait until 0 players are online, rename those folders without spaces during a restart, or pass --force",
                    "exit": 1,
                }
        known = [n for n in files if n not in ch.new]
        new = changes.blobs(repo, "HEAD", files)
        old = changes.blobs(repo, since, known)
        want = old if undo else new

        before, said = self._fetch_many(far, "before", 180 + sum(map(len, want.values())) / push.SLOWEST)
        strange = [x for x in said if not push.ABSENT.search(x)]
        foreign = [n for n in files if before[n] is not None and before[n] not in (old.get(n), new[n])]
        missing = [n for n in files if before[n] is None and n in old]
        if (foreign or missing or strange) and not force:
            return {
                **out,
                "ok": False,
                "uploaded": 0,
                "error": "NOTHING UPLOADED: " + (
                    "files on the server were changed there" if foreign
                    else "files that should be on the server are not there" if missing
                    else "the server could not be read"
                ),
                **({"foreign_changes": foreign[:30]} if foreign else {}),
                **({"not_on_the_server": missing[:30]} if missing else {}),
                **({"sftp_said": strange[:5]} if strange else {}),
                "fix": "bring those changes into the git copy first, or pass --force to write over them" if foreign
                else "check --base and --since, or pass --force to upload anyway" if missing
                else "check SFTP account permissions",
                "exit": 1,
            }
        wrong = self._upload_and_verify(far, want, before)
        if wrong:
            return {
                **out,
                "ok": False,
                "uploaded": len(files) - len(wrong),
                "mismatched": clip(wrong, 30)["items"],
                "error": "read-back mismatch after upload; reload skipped",
                "fix": "re-run the push, or inspect the server files manually",
                "exit": 1,
            }
        reload_args: dict = {"resources": resources, "wait_ms": wait_ms, "refresh": needs_refresh}
        if co_deps:
            reload_args["dependents"] = co_deps
        reload_ans = self.call("reload", reload_args, timeout=timeout)
        if reload_ans.get("ok"):
            return {
                **out,
                "ok": True,
                "uploaded": len(files),
                "verified": f"{len(files)} of {len(files)} files match",
                "reload": reload_ans.get("result"),
            }
        if undo:
            return {
                **out,
                "ok": False,
                "uploaded": len(files),
                "error": reload_ans.get("error") or "console reported errors after undo reload",
                "reload": reload_ans.get("result"),
                "fix": "inspect the reported error and server state",
                "exit": 1,
            }
        # Auto-rollback modified files on reload failure or console error.
        rollback_targets = {n: old[n] for n in files if n in old}
        rollback_wrong: list[str] = []
        rollback_reload: dict = {}
        if rollback_targets:
            rollback_wrong = self._upload_and_verify({n: far[n] for n in rollback_targets}, rollback_targets, before)
            if not rollback_wrong:
                rollback_reload = self.call("reload", reload_args, timeout=timeout)
        return {
            **out,
            "ok": False,
            "uploaded": len(files),
            "rolled_back": bool(rollback_targets) and not rollback_wrong,
            **({"rollback_mismatched": rollback_wrong[:30]} if rollback_wrong else {}),
            **({"rollback_reload": rollback_reload} if rollback_reload else {}),
            "error": reload_ans.get("error") or "console reported errors after reload",
            "reload": reload_ans.get("result"),
            "fix": "fix the reported error, commit, and run server mailbox push again",
            "exit": 1,
        }

    def serve_queue(self, queue_dir: str | Path, *, max_jobs: int = 0, idle_timeout: float = 0.0,
                    repo_dir: str | Path | None = None, poll_s: float = 0.1) -> dict:
        """Process JSON job files dropped into `<queue_dir>/in/` over this single SFTP session."""
        qroot = Path(queue_dir).resolve()
        inbox, outbox = qroot / "in", qroot / "out"
        inbox.mkdir(parents=True, exist_ok=True)
        outbox.mkdir(parents=True, exist_ok=True)
        lock_path = qroot / "busy.lock"
        try:
            fd = os.open(lock_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                fh.write(f"pid={os.getpid()} started={int(time.time())}\n")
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
                jobs = sorted(p for p in inbox.glob("*.json") if p.is_file())
                if jobs:
                    job_file = jobs[0]
                    last_work = time.monotonic()
                    try:
                        job = json.loads(read_text(job_file))
                    except (OSError, ValueError) as e:
                        job = {"id": job_file.stem, "op": "", "_bad": str(e)}
                    jid = str(job.get("id") or job_file.stem)
                    if job.get("_bad"):
                        result = {"id": jid, "ok": False, "error": f"invalid job JSON: {job['_bad']}"}
                    else:
                        op = str(job.get("op") or "")
                        try:
                            if op == "push":
                                target_repo = job.get("repo") or repo_dir
                                if not target_repo:
                                    raise ForgeError("push job needs repo path", "set 'repo' in the job JSON or pass --server")
                                result = {"id": jid, **self.push_live(
                                    target_repo,
                                    since=str(job.get("since") or "live"),
                                    undo=bool(job.get("undo")),
                                    force=bool(job.get("force")),
                                    wait_ms=int(job.get("wait_ms") if job.get("wait_ms") is not None else 6000),
                                )}
                            elif op in ("status", "players", "console", "lua", "sql", "convar", "client_lua", "client_shot", "reload"):
                                result = {"id": jid, **self.call(op, job.get("args") or {}, float(job.get("timeout") or 30.0))}
                            else:
                                result = {"id": jid, "ok": False, "error": f"unknown queue op {op!r}"}
                        except ForgeError as e:
                            result = {"id": jid, "ok": False, "error": str(e), "fix": e.fix}
                    tmp = outbox / f".{jid}.tmp"
                    write_text(tmp, json.dumps(result, ensure_ascii=False, indent=1) + "\n")
                    tmp.replace(outbox / f"{jid}.json")
                    job_file.unlink(missing_ok=True)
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


def plan_push(repo: Path, *, base: str, bridge_name: str, since: str = "live", undo: bool = False, full: bool = False) -> dict:
    """Validate and describe what a live mailbox push or undo would upload without opening SFTP."""
    if since == "working":
        raise ForgeError("server mailbox push uploads what is committed", "commit first, then --since live")
    ch = changes.read(repo, since)
    odd = [n for n in ch.files if re.search(r'["\\\x00-\x1f]', n)]
    if ch.deleted or odd:
        raise ForgeError(
            f"{len(ch.deleted) + len(odd)} files need a hand: deleted files and odd names cannot be pushed live",
            f"handle manually first: {', '.join([*ch.deleted, *odd][:10])}",
        )
    files = [n for n in ch.files if not (undo and n in ch.new)]
    resources = sorted({ch.resource[n] for n in files})
    prof = changes.profile(repo)
    full_restart = {str(x).lower() for x in prof.get("full_restart_resources") or ()}
    blocked = [r for r in resources if r.lower() in PROTECTED or r.lower() == bridge_name.lower() or r.lower() in full_restart]
    if blocked:
        raise ForgeError(
            f"refusing live reload of protected/full-restart resource(s): {', '.join(blocked)}",
            "stop the server and update protected or full_restart_resources with `server push`",
        )
    co_deps = changes.co_dependents_for(repo, resources)
    blocked_deps = [d for d in co_deps if d.lower() in PROTECTED or d.lower() == bridge_name.lower() or d.lower() in full_restart]
    if blocked_deps:
        raise ForgeError(
            f"refusing live reload of protected co-dependent(s): {', '.join(blocked_deps)}",
            "remove protected resources from co_dependents in .fivemforge.json",
        )
    streamed = [n for n in files if Path(n).suffix.lower() in STREAMED_EXTS]
    inside = {n: n.removeprefix(ch.root) for n in files}
    far = {n: f"{base}/{rel}".replace("//", "/") if base else rel for n, rel in inside.items()}
    needs_refresh = (
        (any(f.rsplit("/", 1)[-1] in changes.MANIFESTS for f in files) or bool(streamed))
        if undo
        else (_needs_refresh(ch) or bool(streamed))
    )
    needs_empty = bool(streamed)
    spaced_local = _spaced_in_repo(repo)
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
    most = None if full else 40
    return {
        "ok": True,
        "mode": "mailbox-undo" if undo else "mailbox-push",
        "since": since,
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
        "total": len(files),
    }


def push_live(repo_dir: str | Path, target: str = "", *, base: str = "", bridge: str | None = None, port: int = 22,
              since: str = "live", undo: bool = False, force: bool = False, dry_run: bool = False, test_dir: str | None = None,
              wait_ms: int = 6000, timeout: float = 45.0, full: bool = False) -> dict:
    repo = Path(repo_dir).resolve()
    clean_base = _norm_base(base, test_dir)
    _, bridge_name = _norm_bridge(bridge, clean_base, test_dir)
    if dry_run:
        plan = plan_push(repo, base=clean_base, bridge_name=bridge_name, since=since, undo=undo, full=full)
        return {k: v for k, v in plan.items() if k not in ("all_files", "far", "ch")} | {"dry_run": True}
    with MailboxSession(target, base=base, bridge=bridge, port=port, test_dir=test_dir, repo=repo) as mbox:
        return mbox.push_live(repo, since=since, undo=undo, force=force, wait_ms=wait_ms, timeout=timeout, full=full)
