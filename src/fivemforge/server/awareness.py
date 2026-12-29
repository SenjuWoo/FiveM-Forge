"""What somebody should know before he works on a server that others work on, too: `host sync --full`."""
from __future__ import annotations

from ..util import ForgeError
from . import changes, deploys, panel
from .hosted import Place

BINARY = frozenset("ytd ydr ydd yft ycd ymap ytyp ymt ybn ynv ydec awc rpf dds tga bmp png jpg jpeg webp gif ico ogg mp3 wav flac itd nft ttf otf woff woff2 "
                   "bik mp4 webm zip gz bin pak dat".split())
PROTOCOL = [
    "Use whichever available route is best (panel key, saved SFTP, or a rehearsal with --test). Look at the server first; your copy is not automatically authoritative.",
    "Before editing: git status, the last commits, tag live against HEAD, the state of the server, what the panel log names, and files outside git.",
    "Values set in the game or stored in the database override config files, and some editors write files at runtime: never write over them.",
    "Ask before an upload, a restart, a console command or a change to the database. Afterwards say what ran, what was simulated, and what is only here.",
]


def _is_binary(name: str) -> bool:
    return name.rpartition(".")[2].lower() in BINARY


def prerequisites(at: Place, since: str, *, listed: bool = True) -> dict:
    """What a sync needs, and what of it is there. `listed`: the panel gave its file list when it was asked."""
    repo, inside = at.repo, True
    try:
        changes.git(repo, "rev-parse", "--is-inside-work-tree")
    except ForgeError as e:
        if "not installed" in str(e):
            raise
        inside = False
    head = deploys.commit_of(repo, "HEAD") if inside else ""
    ref = since or "live"
    safe = not ref.startswith("-") and not any(c in ref for c in "\n\r\x00")
    start = (head if ref == "working" else deploys.commit_of(repo, ref) if safe else "") if head else ""
    key = bool((panel.settings(at.cfg) or {}).get("key"))
    sftp = bool(at.cfg.get("target") or at.test_dir)
    missing = [name for name, lacks in (("git_repo", not inside), ("commit", inside and not head), ("baseline_ref", bool(head) and safe and not start),
                                        ("panel_key or sftp_target", not (key or sftp))) if lacks]
    return {"git_repo": inside, "commit": bool(head), "since": ref, "baseline_ref": bool(start), "baseline": start[:12], "panel_key": key,
            "panel_full_scan": key and not at.test_dir and listed, "sftp_target": sftp,
            "file_sources": [name for name, there in (("panel", key), ("sftp", sftp)) if there], "ready": not missing, "missing": missing}


def _state(at: Place) -> dict:
    cfg = panel.settings(at.cfg)
    if at.test_dir:
        return {"running": None, "state": "unknown", "reason": "test_dir rehearsal"}
    if not cfg or not cfg.get("key"):
        return {"running": None, "state": "unknown", "reason": "panel key is not saved" if cfg else "no panel connection saved"}
    got = panel.server_state(cfg)
    return {"running": got.get("running"), "state": got.get("state", "unknown"), **{k: got[k] for k in ("reason", "suspended") if got.get(k)}}


def report(at: Place, look) -> dict:
    repo = at.repo
    dirty = list(dict.fromkeys(path for _, path in changes._status(repo) if not path.startswith(".fivemforge/")))
    log = changes.git(repo, "log", "-5", "--pretty=format:%h%x1f%s%x1f%cI").decode("utf-8", "replace")
    head, live = deploys.commit_of(repo, "HEAD"), deploys.commit_of(repo, "live")
    skipped = look.skipped
    return {
        "git": {"head": head[:12], "branch": changes.git(repo, "rev-parse", "--abbrev-ref", "HEAD").decode("utf-8", "replace").strip(),
                "clean": not dirty, "dirty_count": len(dirty), "dirty_files": dirty[:30]},
        "recent_commits": [dict(zip(("commit", "subject", "date"), line.split("\x1f"))) for line in log.splitlines()],
        "live_tag": {"name": "live", "exists": bool(live), "commit": live[:12], "matches_head": bool(live) and live == head},
        "server": _state(at),
        "panel_activity": {k: v for k, v in look.activity().items() if k != "setup"} or {"mode": "not queried", "note": "add --all"},
        "untracked_packs": list(look.packs()),
        "skipped_ignored": skipped[:30],
        "skipped_binary": [n for n in skipped if _is_binary(n)][:30],
        "untracked_binary": [n for n in look.only_there if _is_binary(n)][:30],
        "binary_compared": sorted(n for n in look.names if _is_binary(n))[:30],
        "protocol": PROTOCOL,
    }
