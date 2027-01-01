"""Send a typed CLI job to an already signed-in local mailbox session."""

from __future__ import annotations

import json
import math
import secrets
import time
from pathlib import Path

from ..util import ForgeError, read_text, write_text

CLIENT_OPS = {"status", "players", "compare", "push", "reload"}


def submit(directory: str | Path, job: dict, *, wait: float) -> dict:
    """Bind to this session. Expired, unclaimed jobs must never upload after the caller has left."""
    root = Path(directory).resolve()
    if job.get("op") not in CLIENT_OPS:
        raise ForgeError("unsupported queue client operation", "choose from " + ", ".join(sorted(CLIENT_OPS)))
    if not math.isfinite(wait) or wait <= 0:
        raise ForgeError("--wait must be a positive number of seconds", "use --wait 120")
    lock = root / "busy.lock"
    if not all((root / d).is_dir() for d in ("in", "out")) or not lock.is_file() or (root / "stop").exists():
        raise ForgeError("no active mailbox session for this queue", "start host mailbox serve with the same --queue",
                         next="fivemforge capabilities host mailbox serve")
    till = time.monotonic() + min(wait, 3)
    while "session=" not in (lease := read_text(lock).strip() if lock.is_file() else "") and time.monotonic() < till:
        time.sleep(0.02)        # a session that begins makes the file first and writes into it a moment later
    if "session=" not in lease:
        raise ForgeError("this mailbox session predates typed queue clients",
                         "check the session and restart serve with the current Forge if necessary")
    jid = f"job-{time.time_ns()}-{secrets.token_hex(6)}"
    pending = root / "in" / f"{jid}.json"
    result = root / "out" / f"{jid}.json"
    tmp = pending.with_suffix(".tmp")
    deadline = time.monotonic() + wait
    try:
        write_text(tmp, json.dumps({**job, "id": jid, "lease": lease, "expires": time.time() + wait}, allow_nan=False))
        tmp.replace(pending)
    finally:
        tmp.unlink(missing_ok=True)
    while True:
        over = time.monotonic() >= deadline or not lock.exists()    # before the look at the answer: a session writes its last one and ends
        if result.is_file():
            try:
                answer = json.loads(read_text(result))
            except (OSError, ValueError) as e:
                raise ForgeError("could not read the job result", f"inspect {result} before retrying") from e
            if not isinstance(answer, dict) or answer.get("job_id") != jid:
                raise ForgeError("mailbox job and response differ", f"inspect {result} before retrying")
            return answer
        if over:
            # Once picked up, a transfer may still be running. Never issue a replacement job here.
            raise ForgeError(f"job {jid} has no confirmed result", f"inspect {result} and the serving terminal before retrying",
                             next="fivemforge guide hosted-server#while-people-play", job_id=jid, result_file=str(result))
        time.sleep(0.05)
