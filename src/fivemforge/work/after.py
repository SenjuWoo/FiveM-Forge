"""Called behind every command that did not fail: ticks the step of a job, keeps what a check said, says when a resource is still the template.

Nothing is written unless somebody began a job (`plan .. --start`), except the memory of a template that `new` leaves in what it made.
"""
from __future__ import annotations

import contextlib
import os
from pathlib import Path

CHECKS = {"check", "test", "boot", "package"}       # commands that judge a resource; their answer is kept
OWN = {"plan", "next", "capabilities"}              # they are about the work, not part of it


def after(name: str, argv: list[str], call, result):
    """The answer, with what the work adds to it."""
    if not isinstance(result, dict) or name in OWN:
        return result
    given = getattr(call, "path", None)
    folder = Path(given) if isinstance(given, str) and name in CHECKS and os.path.isdir(given) else None
    made = _made(name, result)
    file = _job_file(made or folder)
    if file:
        _keep(file, name, argv, made, folder, result)
    if folder and name in ("check", "package"):
        from . import made as memory
        result |= {k: v for k, v in memory.note(folder).items() if k not in result}
    return result


def _made(name: str, result: dict) -> Path | None:
    """The new resource, with the memory of its template in it."""
    if name != "new" or not all(isinstance(result.get(k), str) for k in ("kind", "path")) or not os.path.isdir(result["path"]):
        return None
    from . import made as memory
    folder = Path(result["path"])
    if first := memory.write(folder, result["kind"], result.get("options") or {}):
        result.setdefault("make_it_yours", first)
    return folder


def _job_file(folder: Path | None) -> Path | None:
    from .job import find
    return find(Path.cwd()) or (find(folder) if folder else None)


def _keep(file: Path, name: str, argv: list[str], made: Path | None, folder: Path | None, result: dict) -> None:
    from . import job
    from ..util import ForgeError
    try:
        jobs = job.load(file)
    except ForgeError:
        return      # `next` says that the file is damaged; the command itself did its work
    good = bool(result.get("ok", True)) or name == "host" and result.get("mode") == "sync" and "counts" in result    # a look that found conflicts was one
    changed = good and job.tick(jobs, argv, made.as_posix() if made else "")
    if folder:
        jobs["checks"].setdefault(job.key(file, folder), {})[name] = {"ok": good, "when": job.now(), "says": _says(result), "mark": job.mark(folder)}
    if changed or folder:
        with contextlib.suppress(OSError):      # somebody has the file open; the command itself did its work
            job.save(file, jobs)


def _says(result: dict) -> str:
    """The numbers of an answer in one line."""
    counts = result.get("counts") if isinstance(result.get("counts"), dict) else result
    return ", ".join(f"{counts[k]} {k}" for k in ("errors", "error", "warnings", "warning", "passed", "failed") if isinstance(counts.get(k), int))
