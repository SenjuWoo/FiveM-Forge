"""The door to a server at a hoster: files go there over SFTP for a try (server/trial.py), the resource forge-mailbox restarts and tells what was said.

One session stays open for the whole time. A login with a password is typed once, in a window that stays open: `dev --host <name> --window`.
"""
from __future__ import annotations

import json
import tempfile
from pathlib import Path

from ..server import changes, deploys, hosted, mailbox, quote, trial
from ..util import ForgeError
from .doors import Game
from .files import Plan, is_paper

SETUP = "fivemforge host mailbox init"
WAIT_MS = 8000


class Host(Game):
    listens = 12        # seconds between two looks at the log: each is a file on the disk of the hoster
    stays_up = True     # it does not end because a server is down for a while

    def __init__(self, at: hosted.Place, batch: bool = False):
        super().__init__()
        self.at = at
        self.server = at.repo
        trial_open = trial.read(at.repo)
        self.start = trial_open.get("start") or deploys.commit_of(at.repo, deploys.settle(at.repo, at.name, act=False) or deploys.since_for(at.repo, at.name))
        self.tree_root = changes.read(at.repo, "HEAD").root
        self.trial = trial.begin(at, self.start, self.tree_root)
        self.session = mailbox.MailboxSession(at.cfg["target"], base=at.base, port=at.cfg["port"], test_dir=at.test_dir, repo=at.repo, connection=at.name, batch=batch)
        self.cursor = 0
        self.also: list[str] = []
        self.next_state: dict | None = None
        self.spaced: list[str] = []
        try:
            self.state()
        except ForgeError as e:
            self.session.close()
            raise ForgeError("the server's files can be reached, but the resource forge-mailbox does not answer",
                             "it restarts resources and reads the console there. Put it on the server once, add its lines to server.cfg and restart the server",
                             next=SETUP, said=str(e)) from e
        self.cursor = self._ask("console", {"tail": 1})["cursor"]

    @property
    def root(self) -> Path:
        return self.at.repo / self.tree_root if self.tree_root else self.at.repo

    @property
    def restart(self) -> str:
        return self.at.command("push")

    def _ask(self, op: str, args: dict, timeout: float = 45) -> dict:
        r = self.session.call(op, args, timeout=timeout)
        if not isinstance(r.get("result"), dict):
            raise ForgeError(f"forge-mailbox refused: {r.get('error') or 'no answer'}", "an older one on the server does not know everything: put the present one there", next=SETUP)
        return r["result"]

    def up(self) -> bool:
        return self.session.remote.run.p.poll() is None

    def down(self) -> dict:
        return {"needs": "start", "note": "the connection to the server is gone, nothing was sent", "next": f"fivemforge dev stop --server {quote(self.at.repo)}"}

    def state(self) -> dict:
        if self.next_state:         # a restart answered it already
            out, self.next_state = self.next_state, None
            return out
        s = self._ask("status", {}, 20)
        self.spaced = s.get("spaced_resources") or []
        return {"players": int(s.get("players") or 0), "down": set(s.get("not_started") or ())}

    def said(self) -> tuple[list[str], list[str]]:
        r = self._ask("console", {"since": self.cursor}, 20)
        self.cursor = r["cursor"]
        return r["lines"], self._game()

    def act(self, lines: list[str], resource: str) -> str:
        before = self.state()
        if lines[-1].startswith("stop "):
            self._ask("lua", {"code": f"return StopResource({json.dumps(resource)})"})
            return "stopped"
        deps = [d for d in changes.co_dependents_for(self.at.repo, [resource]) if d.lower() not in mailbox.PROTECTED]
        r = self._ask("reload", {"resources": [resource], "dependents": deps, "refresh": "refresh" in lines, "wait_ms": WAIT_MS}, 60)
        states = r.get("states") or {}
        self.also = [n for n in r.get("restarted") or () if n != resource]
        self.next_state = {"players": before["players"], "down": {n for n in before["down"] if n not in states} | set(r.get("not_started") or ())}
        return str(states.get(resource) or "")

    def pages(self, resource: str) -> list[dict]:
        return []

    # ---- files --------------------------------------------------------------------------------------------------

    def bring(self, name: str, folder: str, todo: Plan, players: int) -> dict:
        """Send the resource as it is here. {} when that worked, else what goes into the answer."""
        if todo.refresh and players and self.spaced:
            return {"ok": False, "needs": "leave", "note": "NOTHING SENT: a refresh stops the resources with a space in their name "
                                                          f"({', '.join(self.spaced[:4])}), and somebody plays. Rename those folders"}
        want = self._work(f"{self.tree_root}{folder}")
        if not want:
            return {}
        bad = trial.send(self.session.remote, self.at, self.trial, want)
        return {"ok": False, "errors": [{"side": "upload", "text": bad.pop("error"), **({"fix": bad["fix"]} if bad.get("fix") else {})}], **{k: v for k, v in bad.items() if k == "next"}} if bad else {}

    def _work(self, folder: str) -> dict[str, bytes | None]:
        """What differs from the server in this folder, as a commit would hold it: line ends as in git, without the files git ignores."""
        repo, spec = self.at.repo, f":(literal){folder}"
        with tempfile.TemporaryDirectory(prefix="forge-dev-") as td:
            own = {"GIT_INDEX_FILE": str(Path(td) / "index")}
            changes.git(repo, "read-tree", self.start, env=own)
            changes.git(repo, "add", "-A", "--", *([spec] if (repo / folder).is_dir() or self._held(folder) else []), env=own, timeout=300)
            tree = changes.git(repo, "write-tree", env=own).decode().strip()
        got = changes._names(changes.git(repo, "diff", "--name-status", "--no-renames", "--relative", "-z", self.start, tree, "--", spec))
        rows = dict(zip(got[1::2], got[::2], strict=True))
        protected = changes.profile(repo).get("server_owned") or ()
        rows = {n: how for n, how in rows.items() if not changes.owned(n, protected) and not is_paper(n[len(folder) + 1:])}
        data = changes.blobs(repo, tree, [n for n, how in rows.items() if how != "D"])
        want: dict[str, bytes | None] = {n: data.get(n) for n in rows}
        known = self.trial["files"]
        back = [n for n in known if n.startswith(folder + "/") and n not in want]       # changed and changed back
        old = changes.blobs(repo, self.trial["originals"], [n for n in back if known[n]["was"]])
        want |= {n: old.get(n) for n in back}
        return {n: d for n, d in want.items() if n not in known or known[n]["sent"] != [trial._hash(d)]}

    def _held(self, folder: str) -> bool:
        return bool(changes.git(self.at.repo, "ls-tree", "-r", "--name-only", self.start, "--", f":(literal){folder}").strip())

    # ---- the end --------------------------------------------------------------------------------------------------

    def close(self) -> dict:
        """Take the try back and let the resources run as they were."""
        try:
            if not self.up():
                return {"ok": False, "error": "the SFTP session had ended", "next": f"fivemforge dev stop --server {quote(self.at.repo)}"}
            return end(self.at, self.session)
        finally:
            self.session.close()


def end(at: hosted.Place, session: mailbox.MailboxSession) -> dict:
    """Used by the watcher with its session, and by `dev stop` with one of its own when the watcher is gone."""
    files = trial.read(at.repo).get("files", {})
    homes = changes.homes(at.repo, set(files))
    out = trial.take_back(session.remote, at)
    if not files or not out.get("ok", True):
        return out
    gone = [n for n, row in files.items() if not row["was"]]
    names = sorted({homes[n] for n in files if n in homes})
    out["then"] = f"your work is here as before: commit it, then `{at.command('push --live')}`"
    try:
        r = session.call("reload", {"resources": names, "refresh": bool(gone), "wait_ms": WAIT_MS}, timeout=60)
        if not r.get("ok"):
            out["to_check"] = f"after the old files were back: {str(r.get('error') or (r.get('result') or {}).get('errors'))[:300]}"
        out["restarted"] = names
    except ForgeError as e:
        out["to_check"] = f"the old files are back, but {', '.join(names)} could not be restarted: {str(e)[:200]}"
    return out
