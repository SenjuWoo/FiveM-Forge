"""An earlier commit as files on the disk, to run it beside the present state."""
from __future__ import annotations

import tarfile
from collections.abc import Callable
from pathlib import Path

from .util import ForgeError, run_proc, which


def old_tree(git: Callable[..., str], repo: Path, ref: str, wanted: list[str], into: Path) -> None:
    """The state of `ref` as files, without the models and textures in stream/: no script reads them, and they are most of a server."""
    pack = into.parent / "old.tar"
    git("archive", "--format=tar", "-o", str(pack), ref, "--", *(f":(top,literal){w}" if w != "." else ":(top)" for w in wanted), ":(top,exclude,glob)**/stream/**")
    with tarfile.open(pack) as tf:
        files = [m for m in tf if m.isreg() or m.isdir()]  # a link in the archive could point anywhere
        tf.extractall(into, members=files, **({"filter": "data"} if hasattr(tarfile, "data_filter") else {}))


def of_commit(path: Path, ref: str, into: Path) -> Path:
    """The folder `path` as it was at `ref`, below `into`; the models and textures stay out."""
    exe = which("git")
    if not exe:
        raise ForgeError("git is not installed or not on PATH", "install git, or give the folder of the old version")
    top = run_proc([exe, "-C", str(path), "rev-parse", "--show-toplevel"], timeout=60)
    if top["code"] or ref.startswith("-"):
        raise ForgeError(f"no folder {ref!r}, and {path} is not inside a git repository", "--old takes the folder of the old version, or a commit, branch or tag")
    repo = Path(top["stdout"].strip()).resolve()

    def git(*args: str) -> str:
        r = run_proc([exe, "-C", str(repo), *args], timeout=900)
        if r["code"]:
            raise ForgeError(f"git {args[0]} failed: {r['stderr'].strip()[:300] or 'it took too long'}", "is it a folder, commit, branch or tag?",
                             next=f'git -C "{repo}" log --oneline -5')
        return r["stdout"]

    commit = git("rev-parse", "--verify", f"{ref}^{{commit}}").strip()
    inside = path.relative_to(repo).as_posix()
    if inside != "." and not git("ls-tree", "-r", "--name-only", commit, "--", f":(top,literal){inside}").strip():
        raise ForgeError(f"{path.name} did not exist at {ref} yet", "give a later commit")
    old = into / repo.name
    old.mkdir(parents=True)
    old_tree(git, repo, commit, [inside], old)
    return old / inside
