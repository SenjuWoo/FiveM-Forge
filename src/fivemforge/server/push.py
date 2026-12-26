"""Upload changed resource files from a local git work copy onto a hosted server over SFTP in one sign-in.

Order:
  1. Diff git `<since>` (default `live`) .. HEAD using `git diff --name-status --no-renames -z`.
  2. Keep ONLY files inside detected resources (never docs/notes/tests), block `server_owned` globs.
  3. Read blobs with one `git cat-file --batch` call (never `git show`, which misparses `[brackets]`).
  4. Wait until `--info` (e.g. /dynamic.json) stops answering if given.
  5. Open ONE SFTP session (user types password directly for remote hosts; never stored or echoed).
  6. Read every existing remote file first; refuse upload if any differs from both `<since>` and `HEAD`.
  7. Put every file using whole quoted paths (never `cd`), read all back, compare exact bytes.
"""
from __future__ import annotations

import fnmatch
import json
import os
import shutil
import subprocess
import tempfile
import time
import urllib.request
from pathlib import Path

from ..resources import find_resources, is_resource
from ..util import ForgeError, read_text, run_proc, which


def _load_profile(repo: Path) -> dict:
    p = repo / ".fivemforge.json"
    if p.is_file():
        try:
            d = json.loads(read_text(p))
            if isinstance(d, dict):
                return d
        except (OSError, ValueError):
            pass
    return {}


def _match_any(rel_path: str, patterns: list[str]) -> bool:
    norm = rel_path.replace("\\", "/")
    name = Path(norm).name
    return any(fnmatch.fnmatch(norm, p.replace("\\", "/")) or fnmatch.fnmatch(name, p) for p in patterns)


def _git_bytes(repo: Path, args: list[str], data: bytes | None = None) -> bytes:
    git_exe = which("git")
    if not git_exe:
        raise ForgeError("git is not installed or not on PATH", "install git first")
    r = subprocess.run([git_exe, "-C", str(repo), *args], input=data, capture_output=True, timeout=60)
    if r.returncode != 0:
        raise ForgeError(
            f"git {' '.join(args[:2])} failed",
            r.stderr.decode("utf-8", errors="replace").strip()[:300] or "check the git ref",
        )
    return r.stdout


def _read_blobs(repo: Path, rev: str, names: list[str]) -> dict[str, bytes]:
    if not names:
        return {}
    req = "".join(f"{rev}:{n}\n" for n in names).encode("utf-8")
    raw = _git_bytes(repo, ["cat-file", "--batch"], data=req)
    out: dict[str, bytes] = {}
    at = 0
    for n in names:
        end = raw.index(b"\n", at)
        header = raw[at:end].decode("utf-8", errors="replace").split()
        if len(header) < 3 or header[1] != "blob":
            raise ForgeError(f"missing blob {rev}:{n}", "verify the git tag/commit exists and contains this file")
        size = int(header[2])
        start = end + 1
        out[n] = raw[start:start + size]
        at = start + size + 1
    return out


def _is_running(info_url: str) -> bool:
    try:
        with urllib.request.urlopen(info_url, timeout=4) as resp:
            return bool(resp.read(16))
    except OSError:
        return False


def _find_sftp() -> str:
    if os.name == "nt":
        win_sftp = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "OpenSSH" / "sftp.exe"
        if win_sftp.is_file():
            return str(win_sftp)
    exe = which("sftp")
    if exe:
        return exe
    raise ForgeError("OpenSSH sftp client not found", "install OpenSSH Client or add sftp to PATH")


def _find_sftp_server() -> tuple[str, dict]:
    if os.name == "nt":
        cand_dirs = [
            Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Git",
            Path(r"C:\PROGRA~1\Git"),
        ]
        for g in cand_dirs:
            srv = g / "usr" / "lib" / "ssh" / "sftp-server.exe"
            if srv.is_file():
                srv_path = str(srv)
                if " " in srv_path:
                    short_cand = Path(r"C:\PROGRA~1\Git\usr\lib\ssh\sftp-server.exe")
                    if short_cand.is_file():
                        srv_path = str(short_cand)
                env = {**os.environ, "PATH": str(g / "usr" / "bin") + os.pathsep + os.environ.get("PATH", "")}
                return srv_path, env
    exe = which("sftp-server")
    if exe:
        return exe, dict(os.environ)
    raise ForgeError("sftp-server not found for --test rehearsal", "install Git for Windows (provides usr/lib/ssh/sftp-server.exe)")


def push(repo_dir, target: str = "", *, base: str = "", info: str = "", local_prefix: str = "",
         port: int = 22, since: str = "live", undo: bool = False, force: bool = False,
         test_dir: str | None = None, dry_run: bool = False) -> dict:
    """Upload or undo changed resource files between `<since>` and HEAD over one SFTP session."""
    repo = Path(repo_dir).resolve()
    if not repo.is_dir():
        raise ForgeError(f"no folder {repo}", "give a git repository folder")
    if not base:
        raise ForgeError("server push needs --base <remote resources folder>", "for example --base /resources or --base resources")
    base_norm = base.rstrip("/")
    profile = _load_profile(repo)
    server_owned = [str(p) for p in (profile.get("server_owned") or ())]

    git_exe = which("git")
    if not git_exe:
        raise ForgeError("git is not installed or not on PATH", "install git first")
    r_diff = run_proc([git_exe, "-C", str(repo), "diff", "--name-status", "--no-renames", "-z", since, "HEAD"], timeout=30)
    if r_diff["code"] != 0:
        raise ForgeError(f"git diff {since} HEAD failed", r_diff.get("stderr") or f"create tag '{since}' or pass --since <ref>")

    res_root = repo / "resources" if (repo / "resources").is_dir() and not is_resource(repo) else repo
    all_res = find_resources(res_root)
    res_prefixes = sorted(
        [(res.path.relative_to(repo).as_posix() + "/", res.name) for res in all_res if repo in res.path.parents],
        key=lambda x: -len(x[0]),
    )
    prefix_filter = local_prefix.replace("\\", "/").strip("/")
    if prefix_filter:
        prefix_filter += "/"

    tokens = r_diff["stdout"].split("\0")
    rows: list[tuple[str, str]] = []
    for i in range(0, len(tokens) - 1, 2):
        st, rel = tokens[i].strip(), tokens[i + 1].replace("\\", "/")
        if rel:
            rows.append((st, rel))

    upload_rows: list[tuple[str, str, str]] = []
    blocked, not_for_server, deleted, spaced = [], [], [], []
    for st, rel in rows:
        if _match_any(rel, server_owned):
            blocked.append(rel)
            continue
        if prefix_filter and not rel.startswith(prefix_filter):
            not_for_server.append(rel)
            continue
        matched = next((rn for pfx, rn in res_prefixes if rel.startswith(pfx)), None)
        if not matched:
            not_for_server.append(rel)
            continue
        if st.startswith("D"):
            deleted.append(rel)
            continue
        if " " in rel:
            spaced.append(rel)
            continue
        upload_rows.append((st, rel, matched))

    if deleted or spaced:
        raise ForgeError(
            "cannot auto-push deleted files or paths with spaces",
            f"handle by hand: {', '.join([*deleted, *spaced][:10])}",
        )

    fresh = {rel for st, rel, _ in upload_rows if st.startswith("A")}
    files = [rel for _, rel, _ in upload_rows if not (undo and rel in fresh)]
    known = [rel for rel in files if rel not in fresh]
    remote_rel_base = prefix_filter or ("resources/" if (repo / "resources").is_dir() and not is_resource(repo) else "")
    far = {rel: f"{base_norm}/{rel[len(remote_rel_base):] if remote_rel_base and rel.startswith(remote_rel_base) else rel}" for rel in files}

    plan = {
        "ok": True,
        "mode": "undo" if undo else "upload",
        "since": since,
        "files": files,
        "new_files": sorted(fresh),
        "remote_paths": [far[n] for n in files],
        "not_for_the_server": not_for_server,
        "blocked_server_owned": blocked,
        "resources": sorted({rn for _, rel, rn in upload_rows if rel in files}),
    }
    if dry_run:
        return plan
    if not files:
        return {**plan, "note": "nothing to upload"}
    if not known:
        raise ForgeError(
            "only newly added files changed (no baseline file for foreign-change check)",
            "upload the new resource/files by hand or commit with one modified file",
        )

    old_blobs = _read_blobs(repo, since, known)
    new_blobs = _read_blobs(repo, "HEAD", files)
    want = old_blobs if undo else new_blobs

    if test_dir:
        there = Path(test_dir).resolve()
        if not (there / base_norm.lstrip("/")).is_dir():
            raise ForgeError(f"test folder {there} has no '{base_norm.lstrip('/')}' subfolder", "create the matching remote base directory in --test")
        if there == repo or repo in there.parents or there in repo.parents:
            raise ForgeError("refusing --test folder equal to, inside, or parent of the repository", "use a separate temp folder outside the project")
        sftp_exe = _find_sftp()
        srv_exe, srv_env = _find_sftp_server()
        cmd = [sftp_exe, "-D", srv_exe]
        popen_kw = {"cwd": str(there), "env": srv_env}
    else:
        if not target:
            raise ForgeError("server push needs <user@host> (or --test <folder>)", "fivemforge server push user@host --base /resources")
        sftp_exe = _find_sftp()
        cmd = [sftp_exe, "-P", str(int(port)), "-o", "ServerAliveInterval=30", target]
        popen_kw = {}
        while info and _is_running(info):
            time.sleep(5)

    stage = Path(tempfile.mkdtemp(prefix="forge-sftp-"))
    try:
        def _gets(kind: str, names: list[str]) -> list[str]:
            # Windows sftp treats [category] as glob in get; replace brackets with ? (unquoted).
            def _pat(p: str) -> str:
                return p.replace("[", "?").replace("]", "?")
            return [f"get {_pat(far[n])} {kind}{files.index(n):04d}" for n in names] + [f"get {_pat(far[known[0]])} {kind}_end"]

        def _got(kind: str, name: str) -> bytes | None:
            fp = stage / f"{kind}{files.index(name):04d}"
            return fp.read_bytes() if fp.is_file() else None

        with subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True, **popen_kw) as proc:
            assert proc.stdin is not None

            def _send(lines: list[str], end_file: str, wait_s: float = 120.0) -> None:
                proc.stdin.write("\n".join(lines) + "\n")
                proc.stdin.flush()
                deadline = time.monotonic() + wait_s
                while not (stage / end_file).exists():
                    if proc.poll() is not None:
                        err = proc.stderr.read().strip()[:300] if proc.stderr else ""
                        raise ForgeError("SFTP session ended before completing", err or "leave the server stopped and run server push again")
                    if time.monotonic() > deadline:
                        raise ForgeError("SFTP transfer timed out", "check connection and try again")
                    time.sleep(0.2)

            def _bye() -> None:
                try:
                    proc.stdin.write("bye\n")
                    proc.stdin.close()
                except OSError:
                    pass
                proc.wait(timeout=15)

            _send([f'lcd "{stage.as_posix()}"'] + _gets("before", known), "before_end")
            foreign = [n for n in known if _got("before", n) not in (old_blobs[n], new_blobs[n])]
            if foreign and not force:
                _bye()
                return {
                    **plan,
                    "ok": False,
                    "uploaded": 0,
                    "error": "NOTHING UPLOADED: remote files differ from both baseline and HEAD",
                    "foreign_changes": foreign,
                    "fix": "merge remote edits into the git copy first, or pass --force",
                    "exit": 1,
                }
            for i, n in enumerate(files):
                (stage / f"put{i:04d}").write_bytes(want[n])
            put_lines = [f'put put{i:04d} "{far[n]}"' for i, n in enumerate(files)]
            _send(put_lines + _gets("after", files), "after_end")
            _bye()

        wrong = [n for n in files if _got("after", n) != want[n]]
        return {
            **plan,
            "ok": not wrong,
            "uploaded": len(files) - len(wrong),
            "verified": f"{len(files) - len(wrong)} of {len(files)} files match",
            **({"mismatched": wrong, "exit": 1} if wrong else {}),
        }
    finally:
        shutil.rmtree(stage, ignore_errors=True)
