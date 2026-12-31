"""The work of other people on the same server. Every upload looks for it by itself, whoever or whatever started it.

- What goes up is read there first: `transfer.inspect`, `mailbox._inspect_delta`.
- `beside`: the other files of the same resources, of those they need and of those that need them. A change there was made without yours,
  and yours without it: both work alone and break together.
- `unseen`: --force writes only over what an earlier answer has shown. Nobody writes over work that nobody looked at.
- `late`: somebody wrote while the upload was being prepared.
"""
from __future__ import annotations

import hashlib
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from ..resources import find_resources
from ..util import save_json
from . import changes, load_state, quote, state_dir, texts

CODE = {".lua", ".js", ".mjs", ".ts", ".tsx", ".jsx", ".vue", ".html", ".css", ".json", ".sql", ".cfg", ".xml", ".meta"}
CONNECTED = 300             # files of connected resources; those of the uploaded resources are all read
BIG = 1_000_000             # a file above this is a bundle or data
TWICE = 30_000_000          # up to this much is read once more right before writing
SEEN = "shown-changes"
BESIDE = "somebody changed other files of the same or of connected resources on the server"
TAKE_IN = "what goes up was written and tested without those changes. Take them in, commit, test both together, then upload"

Fetch = Callable[[dict[str, str], int], tuple[dict[str, bytes | None], list[str]]]


@dataclass
class Beside:
    """there: what lies on the server for each file that somebody changed."""

    read: int = 0
    there: dict[str, bytes | None] = field(default_factory=dict)
    not_read: int = 0

    def said(self, sent: int) -> dict:
        out = {"others": f"nobody else changed the {sent} files of this upload or the {self.read} read beside them"}
        if self.not_read:
            out["others_not_read"] = f"{self.not_read} files of connected resources; `host sync --all` reads everything"
        return out


def beside(repo: Path, ch: changes.Changes, far: Callable[[str], str], fetch: Fetch) -> Beside:
    """Files near this upload that are on the server neither as in the last upload nor as here."""
    held = set(changes._names(changes.git(repo, "ls-tree", "-r", "-z", "--name-only", ch.base_commit)))
    going = {*ch.files, *ch.deleted}
    owns = changes.profile(repo).get("server_owned") or ()
    home = changes.homes(repo, held)
    mine = set(ch.resources())
    near = [n for n in sorted(held - going) if n.startswith(ch.root) and Path(n).suffix.lower() in CODE and not changes.owned(n, owns)]
    own = [n for n in near if home.get(n) in mine]
    connected = _connected(repo, mine)
    around = [n for n in near if home.get(n) in connected]
    out = Beside(not_read=max(0, len(around) - CONNECTED))
    was = {n: b for n, b in changes.blobs(repo, ch.base_commit, own + around[:CONNECTED]).items() if len(b) < BIG}
    if not was:
        return out
    there, _ = fetch({n: far(n) for n in was}, sum(map(len, was.values())))
    out.read = sum(b is not None for b in there.values())
    out.there = {n: b for n, b in there.items() if b is not None and not texts.same(b, was[n])}
    return out


def _connected(repo: Path, mine: set[str]) -> set[str]:
    """What these resources need, and what needs them."""
    needs = {r.name: set(r.dependencies()) for r in find_resources(repo) if r.manifest_path}
    out = set().union(*(needs.get(n, set()) for n in mine), (n for n, d in needs.items() if d & mine))
    return (out | set(changes.co_dependents_for(repo, sorted(mine)))) - mine


def _mark(data: bytes | None) -> str:
    return "gone" if data is None else hashlib.sha256(data).hexdigest()


def unseen(repo: Path, server: str, there: dict[str, bytes | None]) -> list[str]:
    """Of these changes the ones no answer has shown yet. From now on they count as shown: the answer that asks names them."""
    seen = load_state(repo, SEEN)
    known = seen.get(server) or {}
    new = [n for n, data in there.items() if known.get(n) != _mark(data)]
    if new:
        seen[server] = {**known, **{n: _mark(there[n]) for n in new}}
        save_json(state_dir(repo) / f"{SEEN}.json", seen)
    return new


def may_force(repo: Path, server: str, there: dict[str, bytes | None], force: bool) -> tuple[bool, dict]:
    """(whether --force counts for all of this, what the answer says about it)"""
    new = unseen(repo, server, there)
    if not force:
        return False, {"force": "--force writes over the work of somebody else. Ask that person first; what lies there now is kept in git"}
    return not new, {"force": "--force did not count: these changes were not shown before. Look at them, ask who made them, then run it again"} if new else {}


def live(plan: dict, diff: dict, before: dict, server: str, base: str, fetch: Fetch, *, undo: bool, force: bool) -> tuple[dict, dict]:
    """For a live upload: (what stands against it, else what was looked at)."""
    if diff.get("read_errors"):
        return diff, {}
    ch = plan["ch"]
    near = Beside() if undo else beside(ch.repo, ch, lambda n: f"{base}/{n.removeprefix(ch.root)}".lstrip("/") if base != "/" else f"/{n.removeprefix(ch.root)}", fetch)
    changed = {n: before[n] for k in ("foreign_changes", "not_on_the_server") for n in diff.get(k, ())} | near.there
    if not changed:
        return {}, near.said(len(before))
    counts, said = may_force(ch.repo, server, changed, force)
    if counts:
        return {}, {"written_over": sorted(set(changed) - set(near.there))}
    if near.there and "error" not in diff:
        diff = {**diff, "error": BESIDE, "fix": TAKE_IN}
    return {**diff, **({"beside_yours": sorted(near.there)[:30]} if near.there else {}), **said,
            "next": f"fivemforge host sync --all --apply --server {quote(ch.repo)}"}, {}


def late(job, there: dict[str, bytes | None], fetch: Fetch) -> list[str]:
    """What changed on the server since it was read for this upload."""
    size = sum(len(b) for b in there.values() if b)
    if size > TWICE:
        return []
    again, _ = fetch(job.far, size)
    return [n for n in job.far if again[n] != there[n]]
