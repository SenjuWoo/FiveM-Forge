"""One upload as a set of files: what may lie there now, what shall lie there afterwards. Push, rollback and the rehearsal are this same thing.

    job = Job(base, far, now, want, aside)
    there, against = inspect(remote, job)       reads every file first; `against` names what somebody else changed
    rehearse(job, there)                        does it and takes it back, on a copy of these files on this PC
    wrong = carry_out(remote, job, there)       writes, puts away, reads back; the files that are not as wanted
"""
from __future__ import annotations

import shutil
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

from ..util import ForgeError
from . import texts
from .sftp import Remote

REHEARSE_MOST = 64_000_000  # bytes; a map pack is not copied twice to prove that files can be copied


@dataclass
class Job:
    base: str                                                       # the remote resources folder
    far: dict[str, str]                                             # name -> remote path
    now: dict[str, list[bytes | None]]                              # what may lie there: each of these is ours
    want: dict[str, bytes | None]                                   # None: not there any more
    aside: str = ""                                                 # remote folder for files that go; outside of the resources
    moved: dict[str, str] = field(default_factory=dict)             # name -> where it was put

    def __post_init__(self):
        self.moved = {n: f"{self.aside}/{self.far[n].removeprefix(self.base).lstrip('/')}" for n, data in self.want.items() if data is None}


def aside_folder(base: str, n: int) -> str:
    """Beside the resources folder: a removed resource that lies inside it would still be found and started."""
    parent, _, name = base.rstrip("/").rpartition("/")
    if not name or name == ".":
        raise ForgeError("this login starts inside the resources folder, so there is no place outside of it for the files that go",
                         "leave them there with --leave-removed and delete them in the panel of the host, or sign in with an account that starts one folder higher")
    return f"{parent}/forge-removed/{n}" if parent or base.startswith("/") else f"forge-removed/{n}"


def inspect(remote: Remote, job: Job) -> tuple[dict[str, bytes | None], dict]:
    there, strange = remote.fetch(job.far, sum(len(d) for d in job.want.values() if d))
    foreign, missing = [], []
    for n, data in there.items():
        ours = [*job.now[n], job.want[n]]
        if data is None:
            if None not in ours:
                missing.append(n)
        elif not any(texts.same(data, x) for x in ours):
            foreign.append(n)
    against = {k: v for k, v in (("foreign_changes", foreign), ("not_on_the_server", missing), ("sftp_said", strange[:5])) if v}
    return there, against


def carry_out(remote: Remote, job: Job, there: dict[str, bytes | None]) -> list[str]:
    put = {n: data for n, data in job.want.items() if data is not None and there[n] != data}
    go = [n for n, data in job.want.items() if data is None and there[n] is not None]
    if go:
        _put_aside(remote, job, go, there)
    remote.folders([job.far[n] for n in put if there[n] is None], job.base)
    remote.put({n: job.far[n] for n in put}, put)
    after, _ = remote.fetch(job.far, sum(map(len, put.values())))
    wrong = [n for n in job.far if after[n] != job.want[n]]
    return wrong


class Untouched(ForgeError):
    """It failed before the first file of the server was changed for good."""


def _put_aside(remote: Remote, job: Job, go: list[str], there: dict[str, bytes | None]) -> None:
    said = remote.folders([job.moved[n] for n in go], job.base.rpartition("/")[0] or ("/" if job.base.startswith("/") else ""))
    remote.move([(job.far[n], job.moved[n]) for n in go])
    kept, _ = remote.fetch({n: job.moved[n] for n in go})
    lost = [n for n in go if kept[n] != there[n]]
    if lost:
        remote.move([(job.moved[n], job.far[n]) for n in go if n not in lost])
        raise Untouched(f"NOTHING UPLOADED: {len(lost)} files that go could not be put aside into {job.aside}: {lost[0]}",
                        "this account may not write there. Leave them on the server with --leave-removed and delete them in the panel of the host",
                        **({"sftp_said": said[:3]} if said else {}))


def back(job: Job, there: dict[str, bytes | None], aside: str) -> Job:
    """The way back: the server as it was read, from the server as the job leaves it."""
    return Job(job.base, job.far, {n: [data] for n, data in job.want.items()}, dict(there), aside)


def rehearse(job: Job, there: dict[str, bytes | None]) -> dict:
    """Do it and undo it on a copy, with the same program and the same commands. The way back is proven before the first byte is written."""
    size = sum(len(d) for part in (there, job.want) for d in part.values() if d)
    if size > REHEARSE_MOST:
        return {"done": False, "why": f"{size // 1_000_000} MB are too much to copy for a rehearsal; the old files are kept in git all the same"}
    box = Path(tempfile.mkdtemp(prefix="forge-rehearsal-"))
    base = job.base.lstrip("/")
    try:
        far = {n: path.lstrip("/") for n, path in job.far.items()}
        (box / base).mkdir(parents=True, exist_ok=True)
        for n, data in there.items():
            if data is not None:
                (box / far[n]).parent.mkdir(parents=True, exist_ok=True)
                (box / far[n]).write_bytes(data)
        forth = Job(base, far, job.now, job.want, job.aside.lstrip("/"))
        with Remote(test_dir=box) as remote:
            bad = carry_out(remote, forth, there)
            if not bad:
                bad = carry_out(remote, back(forth, there, forth.aside + "-back" if forth.aside else aside_folder(base, 0)), dict(job.want))
        return {"done": True, "ok": not bad, **({"differs": bad[:10]} if bad else {})}
    except (ForgeError, OSError) as e:
        return {"done": False, "why": str(e)[:200]}
    finally:
        shutil.rmtree(box, ignore_errors=True)
