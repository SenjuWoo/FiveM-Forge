"""What changed on the server since the last upload, and bring it into the project.

    host sync                 the files that wait for an upload, compared with the server
    host sync --all           every file of the project; with a panel key only what its log names since the last time
    host sync --apply         takes what only the server changed, merges what both changed, leaves marks where the same lines differ
    --accept F, --keep F      decide a file yourself: the version of the server, or yours

Nothing on the server is touched, and without --apply no file of the project. With --dry-run not even the forge remembers how far it read the
log of the panel; without it, a look that found nothing to take does.
"""
from __future__ import annotations

import re
import time
from dataclasses import dataclass, field
from pathlib import Path

from ..util import ForgeError, clip
from . import awareness, changes, deploys, hosted, looked, oldcopy, state_dir, texts, trial
from .compare import MEANS, Verdicts, classify
from .serverfiles import Look, Unreadable


@dataclass
class Scene:
    """The project as the comparison sees it."""
    at: hosted.Place
    ch: changes.Changes
    since: str              # as shown
    start: str              # commit the server is taken to hold
    head: str
    own: bool               # `start` is the bookmark of this server, so it may move
    held: dict[str, set[str]]
    home: dict[str, str]    # tracked file -> resource


def sync(repo_dir, target: str = "", *, base: str = "", info: str = "", port: int | None = None, since: str = "", all_files: bool = False,
         apply: bool = False, dry_run: bool = False, test_dir: str | None = None, full: bool = False, no_activity: bool = False,
         panel_full_hours: float | None = None, include_untracked: bool = False, accept: list[str] | None = None, keep: list[str] | None = None) -> dict:
    if apply and dry_run:
        raise ForgeError("--apply writes, --dry-run does not", "leave one of them out; without --apply nothing is written anyway")
    at = hosted.place(repo_dir, target, base=base, info=info, port=port, test_dir=test_dir)
    trial.need_none(at.repo, at.name, test_dir)
    settings = changes.profile(at.repo)
    scene = _scene(at, since)
    accepted, kept = _named(at.repo, accept, "--accept"), _named(at.repo, keep, "--keep")
    if accepted & kept:
        raise ForgeError(f"--accept and --keep both name {sorted(accepted & kept)[0]}", "one of them")
    all_files = all_files or scene.since == "HEAD"  # nothing is known about this server yet
    look, odd = _look(scene, settings, sorted(accepted | kept), all_files=all_files, no_activity=no_activity, full_hours=panel_full_hours,
                      include_untracked=include_untracked or bool(settings.get("include_untracked")))
    look.choose()
    mine = {n: _here(at.repo, n) for n in look.names}
    out: dict = {"ok": True, "mode": "sync", "since": scene.since, **at.said, "to": at.base,
                 "scope": "all resource files" if all_files else f"files changed since {scene.since}"}
    try:
        theirs = look.read(sum(len(d) for d in mine.values() if d))
    except Unreadable as e:
        return {**out, "ok": False, "error": str(e), "fix": e.fix, **e.extra, "prerequisites": awareness.prerequisites(at, since, listed=not look.list_error),
                "coverage": look.coverage(full), **({"activity": look.activity()} if look.feed else {}), "exit": 1}
    if look.mode != "incremental" and all_files and theirs and not any(b is not None for b in theirs.values()):
        raise ForgeError(f"not one of the {len(theirs)} files of the project lies below {at.base} on the server", "is that the folder with the resources, as the SFTP program "
                         "shows it? Give the right one with --base. A server that is still empty: upload the folder once with an SFTP program, then run this again", next=at.command("connections"))
    unknown = sorted((accepted | kept) - theirs.keys())
    if unknown:
        raise ForgeError(f"{unknown[0]} is no file of this comparison", "name it as the lists of `host sync` do; for a file that is not in git add --include-untracked")
    mine.update({n: _here(at.repo, n) for n in look.names if n not in mine})
    before = changes.blobs(at.repo, scene.start, [n for n in look.names if n in scene.held[scene.start]])
    earlier = _earlier({} if since or test_dir else deploys.brought(at.repo, at.name), mine, theirs)
    known = {**before, **earlier.base}
    asked = {n: b for n, b in theirs.items() if b is not None and mine[n] is not None and not texts.same(b, mine[n]) and not texts.same(b, known.get(n))}
    old = oldcopy.origins(at.repo, asked, known, scene.head, scene.start) if asked else {}
    found = classify(look.names, mine, theirs, known, old, accepted, kept, earlier.marked)
    out.update(ok=not found["conflicts"], counts={k: len(v) for k, v in found.groups.items()}, **at.said)
    _describe(out, found, look, old, odd, full)
    if full:
        out.update(awareness=awareness.report(at, look), prerequisites=awareness.prerequisites(at, since))
    if found["conflicts"]:
        out["exit"] = 1
    if apply:
        _apply(out, scene, look, found, mine, theirs, before, full)
    else:
        if not (dry_run or found.groups.keys() - {"same", "local_changed", "only_local", "removed_here"}):
            look.remember([])
        _looked(out, found, at, all_files, include_untracked, since, earlier)
    if not (dry_run or test_dir):
        _write_down(out, at, look, found, earlier, apply, all_files and not since, bool(settings.get("include_untracked")))
    return out


def _write_down(out: dict, at: hosted.Place, look: Look, found: Verdicts, earlier: Earlier, applied: bool, whole: bool, wants_all: bool) -> None:
    """For the notice of every command: only a look at everything says what others did, and an --apply what became of it."""
    if not (whole or applied):
        return
    undecided = [n for n in found["conflicts"] if applied or n in earlier.marked | earlier.undecided]
    others = set() if wants_all else set(look.included)     # compared because somebody asked once: no work that waits
    waiting = [] if applied else sorted({*found.write, *found["conflicts"]} - {*undecided, *others})
    new = looked.record(at.repo, at.name, look, whole=whole, waiting=waiting, undecided=undecided)
    if new and whole:
        out["new_on_server"] = new


@dataclass
class Earlier:
    """What an --apply brought that is not uploaded yet, and what became of it here."""
    base: dict[str, bytes | None] = field(default_factory=dict)     # worked on since: compared with what the --apply read, not with the last upload
    marked: set[str] = field(default_factory=set)                   # its marks are still in the file
    undecided: set[str] = field(default_factory=set)                # here as before the --apply, there as it was read: --keep or --accept


def _earlier(brought: dict, mine: dict, theirs: dict) -> Earlier:
    """Without this a second --apply would put its marks around what somebody has just resolved by hand."""
    out = Earlier()
    for n, (how, there, here) in brought.items():
        if n not in mine or n not in theirs:
            continue
        if texts.has_markers(mine[n] or b""):
            out.marked.add(n)
        elif not texts.same(mine[n], here):
            out.base[n] = there
        elif how == "merge" and texts.same(theirs[n], there):
            out.undecided.add(n)
    return out


# ---- what is compared with what ---------------------------------------------------------------------------------------------


def _scene(at: hosted.Place, given: str) -> Scene:
    repo = at.repo
    _baseline(at, given)
    head, mark, settled = deploys.commit_of(repo, "HEAD"), deploys.bookmark(repo, at.name), ""
    if not given and not at.test_dir:
        try:
            settled = deploys.settle(repo, at.name, act=False)
        except ForgeError:
            pass  # the last sync is not committed yet: compared with the last upload again
    since = given or settled or next((r for r in (mark, "live") if deploys.commit_of(repo, r)), "HEAD")
    ch = changes.read(repo, since)
    start = ch.base_commit or head
    held = {rev: set(changes._names(changes.git(repo, "ls-tree", "-r", "-z", "--name-only", rev))) for rev in {start, head}}
    marked = deploys.commit_of(repo, mark)
    return Scene(at, ch, given or (mark if marked else since), start, head, since != "working" and (not given or start == marked), held,
                 changes.homes(repo, held[head] | held[start]))


def _baseline(at: hosted.Place, given: str) -> None:
    repo = at.repo
    ready = awareness.prerequisites(at, given)
    if not ready["git_repo"]:
        raise ForgeError(f"sync needs a git work copy with one baseline commit (no git repository in {repo})",
                         'once, in the project folder: git init && git add -A && git commit -m "baseline" && git tag live; then fivemforge host sync --all',
                         next="fivemforge host sync --all", prerequisites=ready)
    if not ready["commit"]:
        raise ForgeError(f"sync needs one baseline commit in {repo} (the repository has no commit yet)",
                         'commit once: git add -A && git commit -m "baseline" && git tag live; then fivemforge host sync --all',
                         next="fivemforge host sync --all", prerequisites=ready)
    if given and "baseline_ref" in ready["missing"]:
        raise ForgeError(f"the baseline reference --since {given!r} does not exist in {repo}",
                         f"if your last commit is what lies on the server: git tag {given} HEAD. Without --since the forge compares with the last commit "
                         "and sets the tag itself", next="fivemforge host sync --all --apply", prerequisites=ready)


def _named(repo: Path, files: list[str] | None, option: str) -> set[str]:
    out = set()
    for f in files or []:
        n = f.replace("\\", "/").removeprefix("./")
        if Path(f).is_absolute():
            try:
                n = Path(f).resolve().relative_to(repo).as_posix()
            except ValueError as e:
                raise ForgeError(f"{option} {f} lies outside of the project", "name the file as the lists of `host sync` do") from e
        out.add(n)
    return out


def _here(repo: Path, name: str) -> bytes | None:
    p = repo / name
    return p.read_bytes() if p.is_file() else None


def _look(scene: Scene, settings: dict, named: list[str], **how) -> tuple[Look, list[str]]:
    ch, owns, tracked = scene.ch, settings.get("server_owned") or (), scene.held[scene.head]
    mine = [n for n in dict.fromkeys([*ch.files, *ch.deleted, *ch.uncommitted, *(n for n in named if n in tracked)]) if not changes.owned(n, owns)]
    every = [n for n in sorted(tracked) if n.startswith(ch.root) and n in scene.home and not changes.owned(n, owns)]
    odd = [n for n in dict.fromkeys([*every, *mine]) if re.search(r'["\\\x00-\x1f]', n)]
    every, mine = [n for n in every if n not in odd], [n for n in mine if n not in odd]
    if how["all_files"]:
        every = list(dict.fromkeys([*every, *mine]))
    return Look(scene.at, ch, changed=mine, everything=every, tracked=sorted(tracked), owned=owns, **how), odd


# ---- the answer ------------------------------------------------------------------------------------------------------------------


def _describe(out: dict, found: Verdicts, look: Look, old: dict, odd: list[str], full: bool) -> None:
    cut = []
    for group, names in found.groups.items():
        if group == "same" and not full:
            continue
        out[group] = names if full else clip(names, 10 if group in ("local_changed", "only_local") else 30)["items"]
        if len(out[group]) < len(names):
            cut.append(f"{len(names) - len(out[group])} of {group}")
    most = None if full else 30
    based = {n: old[n].version.shown() for g in ("old_copy", "reverted") for n in found[g]}
    out.update({k: v for k, v in (
        ("means", {k: MEANS[k] for k in found.groups if k in MEANS}), ("merge_kinds", dict(list(found.kinds.items())[:most])),
        ("older_version", dict(list(based.items())[:most])), ("unsupported_names", odd[:30]),
        ("not_shown", f"{', '.join(cut)}: --full" if cut else "")) if v})
    out["file_source"] = look.source
    out["coverage"] = look.coverage(full)
    if look.feed:
        out["activity"] = look.activity()
    if look.warning():
        out["warning"] = look.warning()
    if not found.groups:
        since = f" since {look.state['timestamp']}" if look.state else ""
        out["note"] = f"the panel activity feed reports no changed tracked resource files{since}" if look.mode == "incremental" else "no resource files in this comparison"


def _looked(out: dict, found: Verdicts, at: hosted.Place, all_files: bool, include_untracked: bool, since: str, earlier: Earlier) -> None:
    """Nothing was written; the next command looks at the same files."""
    out["dry_run"] = True
    again = [x for x in ("--all" if all_files else "", "--include-untracked" if include_untracked else "", f"--since {since}" if since else "") if x]
    if earlier.marked or earlier.undecided & set(found["conflicts"]):
        out["note"] = "only looked: nothing was written. The last --apply left files that nobody has decided yet"
        out["next"] = looked.decide(at.command("sync --all --apply"))
    elif found.write or found["conflicts"]:
        out["note"] = "only looked: nothing was written"
        out["next"] = at.command(" ".join(["sync --apply", *again]))
    elif found.groups.keys() - {"same"}:
        out["next"] = at.command("push --dry-run")
    else:
        out.setdefault("note", "the server and the project are the same")
        out["next"] = at.command("history" if all_files else "sync --all")


# ---- --apply --------------------------------------------------------------------------------------------------------------------------


def _apply(out: dict, scene: Scene, look: Look, found: Verdicts, mine: dict, theirs: dict, before: dict, full: bool) -> None:
    repo, stamp = scene.at.repo, time.strftime("%Y%m%d-%H%M%S")
    saved, beside = state_dir(repo) / "sync-backup" / stamp, state_dir(repo) / "sync-theirs" / stamp
    for n, data in found.write.items():
        here = repo / n
        if here.is_file():
            _write(saved / n, mine[n])
        if data is not None:
            _write(here, data)
        elif here.is_file():
            here.unlink()  # its bytes lie in `backup`
    for n in found["conflicts"]:
        _write(beside / n, theirs[n])
    done = list(found.write)
    out.update(applied=len(done), applied_files=done if full else clip(done, 30)["items"])
    out.update({k: str(p) for k, p in (("backup", saved), ("server_copies", beside)) if p.exists()})
    look.remember(_note_server(out, scene, theirs, before, found))
    if found["conflicts"]:
        out["next"] = looked.decide(scene.at.command("sync --all --apply"))
    elif done:
        more = " ..." if len(done) > 6 else ""
        out["next"] = f'look at them with git diff, then: git add -- {" ".join(_quoted(n) for n in done[:6])}{more} && git commit -m "Changes from the server"'
    else:
        out["next"] = scene.at.command("push --dry-run" if found.groups.keys() - {"same"} else "history")


def _quoted(name: str) -> str:
    return f'":(literal){name}"' if re.search(r"[\[\]*? ]", name) else name


def _write(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)


def _note_server(out: dict, scene: Scene, theirs: dict, before: dict, found: Verdicts) -> list[str]:
    """Keep the server, as it was read, as a commit. The next upload starts from there once the project holds the result.

    Returns the files that are not settled: the activity log will not name them again.
    """
    at, repo, known = scene.at, scene.at.repo, scene.held[scene.head]
    differs = {n: b for n, b in theirs.items() if not texts.same(b, before.get(n))}
    if not scene.own or at.test_dir:
        return list(differs)
    ignored = _ignored(repo, [n for n in differs if n not in known])
    differs = {n: b for n, b in differs.items() if n not in ignored}
    if not differs:
        if scene.since == "HEAD":
            _mark(out, at, scene.head)
        else:
            _settle(out, at)
        return []
    server = deploys.keep(repo, at.name, scene.start, differs, f"The server as `host sync` found it on {time.strftime('%Y-%m-%d')}\n")
    committed = changes.blobs(repo, scene.head, [n for n in differs if n in known])
    files = {}
    for n in differs:
        now = _here(repo, n)
        if n in found["conflicts"]:
            files[n] = "merge"
        elif not texts.same(now, committed.get(n)):
            files[n] = "delete" if now is None else "take" if texts.same(now, theirs[n]) else "merge"
    deploys.set_pending(repo, at.name, server, files)
    if files:
        out["pending"] = f"{len(files)} files have to be committed before the next upload; until then `host push` refuses, so that nothing of the server is lost"
        return list(differs)
    _settle(out, at)
    return []


def _settle(out: dict, at: hosted.Place) -> None:
    server = deploys.settle(at.repo, at.name)
    if server:
        _mark(out, at, server)


def _mark(out: dict, at: hosted.Place, commit: str) -> None:
    name = deploys.bookmark(at.repo, at.name)
    changes.git(at.repo, "tag", "-f", name, commit)
    out["bookmark"] = f"tag {name} now names what lies on the server"


def _ignored(repo: Path, names: list[str]) -> set[str]:
    """Files git does not follow by the rules of the project: compared when asked for, but never part of a commit."""
    if not names:
        return set()
    try:
        return set(changes._names(changes.git(repo, "check-ignore", "-z", "--stdin", data="".join(f"{n}\0" for n in names).encode("utf-8", "surrogateescape"))))
    except ForgeError:
        return set()  # git ends with 1 when none is ignored
