"""What lies on the server of the files a sync asks about: which ones, from where, and what stays unseen.

    look = Look(at, ch, names, ...)
    look.choose()            the activity log of the panel names what was written since the last time, or everything is listed
    theirs = look.read()     {name: bytes, None when it is not there}, over the panel when its key may, else over SFTP
    look.remember(open)      the place in the activity log; only after the caller wrote everything it had to write

The activity log misses what a script on the server writes itself, and it is pruned by the host. So a full look comes back every day, and
whenever the log does not reach back to the last place.
"""
from __future__ import annotations

import re
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

from ..util import ForgeError
from . import changes, panel
from .hosted import Place

SHOWN = 40


def to_name(path: str, base: str, root: str) -> str:
    """A path of the panel or the server as the name in the project: resources/... when its root is that."""
    p, b, r = (str(x or "").replace("\\", "/").strip("/") for x in (path, base, root))
    if b and (p == b or p.startswith(b + "/")):
        rel = p[len(b):].strip("/")
    else:
        hay, marker = "/" + p, f"/{r or 'resources'}/"
        at = hay.rfind(marker)
        rel = hay[at + len(marker):] if at >= 0 else p
    return f"{r}/{rel}".strip("/") if r else rel.strip("/")


def _due(state: dict, hours: float) -> bool:
    last = state.get("full_at") or ""
    if hours <= 0 or not last:
        return hours > 0
    try:
        then = datetime.fromisoformat(last.replace("Z", "+00:00"))
    except ValueError:
        return True
    then = then if then.tzinfo else then.replace(tzinfo=timezone.utc)
    return (datetime.now(timezone.utc) - then).total_seconds() >= hours * 3600


class Unreadable(ForgeError):
    """Neither the panel nor SFTP gives the files."""


class Look:
    def __init__(self, at: Place, ch: changes.Changes, *, changed: list[str], everything: list[str], tracked: list[str], all_files: bool,
                 owned=(), include_untracked: bool = False, no_activity: bool = False, full_hours: float | None = None):
        self.at, self.ch, self.all_files, self.owned = at, ch, all_files, owned
        self.changed, self.everything = changed, everything
        self.include_untracked, self.no_activity = include_untracked, no_activity
        self.under_root = [n for n in tracked if n.startswith(ch.root)]
        self.names = list(everything if all_files else changed)
        self.panel = panel.settings(at.cfg)
        self.feed = self.panel if all_files else None
        if self.feed is not None and full_hours is not None:
            self.feed["full_hours"] = _hours(full_hours)
        self.key = panel.cursor_key(self.feed, at.base) if self.feed else ""
        self.state = panel.load_cursor(at.repo, self.key) if self.feed else None
        self.next_state: dict | None = None
        self.paths: dict[str, str] = {}         # name -> the path the panel knows it by
        self.mode, self.reason, self.fallback, self.file_fallback, self.source = "", "", "", "", "none"
        self.entries, self.events, self.pages, self.due = 0, 0, 0, False
        self.listed, self.known, self.list_error = "none" if all_files else "changes", False, ""
        self.on_server: int | None = None
        self.only_there: list[str] = []         # on the server, not in git
        self.there: dict[str, str] = {}         # the same with what changes when somebody writes the file: size and day, or the time in the log
        self.included: list[str] = []

    # ---- which files ---------------------------------------------------------------------------------------------------

    def choose(self) -> None:
        if not self.all_files:
            return
        if self.feed is not None:
            self._ask_the_log()
        if self.mode != "incremental":
            self._list()

    def _ask_the_log(self) -> None:
        self.mode = "full"
        if self.no_activity:
            self.reason = "--no-activity"
            return
        self.due = self.state is not None and _due(self.state, float(self.feed.get("full_hours") or 0))
        wider = self.state is not None and self.include_untracked and not self.state["untracked"]
        whole = self.state is None or self.due or wider
        got = panel.fetch_activity(self.feed, full=True) if whole else panel.fetch_activity(self.feed, cursor=self.state, full=False)
        self.pages = int(got.get("pages") or 0)
        if not got.get("ok"):
            self.fallback = str(got.get("reason") or "activity feed unavailable")
        elif got.get("gap"):
            self.fallback = "activity log pruned or older than the last cursor"
        if whole:
            self.reason = "periodic full check" if self.due else "first full check" + (" with --include-untracked" if wider else "")
        elif not self.fallback:
            self._from_the_log(got)
            return
        if got.get("ok"):
            self.next_state = self._place(got.get("newest"), panel.now_iso())

    def _place(self, newest, full_at: str) -> dict:
        """Where the next look begins. Entries of the same second may still be missing, so the known ones of that second are kept."""
        newest = newest if isinstance(newest, dict) and newest.get("timestamp") else {"timestamp": panel.now_iso(), "ids": []}
        state = {"timestamp": str(newest["timestamp"]), "ids": [str(x) for x in newest.get("ids") or [] if x], "full_at": full_at, "updated_at": panel.now_iso()}
        if self.state and self.state["timestamp"] == state["timestamp"]:
            state["ids"] = list(dict.fromkeys([*self.state["ids"], *state["ids"]]))
        return state

    def _from_the_log(self, got: dict) -> None:
        entries = list(got.get("newer") or [])
        paths = list(dict.fromkeys([*panel.extract_paths(entries), *self.state["pending"]]))
        self.mode, self.entries, self.events = "incremental", len(entries), len(paths)
        hits, self.paths = panel.match(paths, self._variants(self.everything))
        keep = {*hits, *self.changed}
        self.names = [n for n in dict.fromkeys([*self.everything, *self.changed]) if n in keep]
        known, hit = set(self.under_root), set()
        panel.match(paths, self._variants(self.under_root), matched_paths=hit)
        found = {name: raw for raw in paths if panel._norm_path(raw) not in hit and (name := to_name(raw, self.at.base, self.ch.root))
                 and name.startswith(self.ch.root) and name not in known}
        self.listed, self.known = "activity", True
        self._extra(found, {p: f"log {e.get('timestamp', '')}" for e in map(panel._entry, entries) if e for p in panel.extract_paths([e])}, only_files=True)
        full_at = self.state.get("full_at") or ""
        newest = panel.newest_cursor(entries) if entries else got.get("newest")
        if newest and newest.get("timestamp") and panel._parse_ts(newest["timestamp"]) >= panel._parse_ts(self.state["timestamp"]):
            self.next_state = self._place(newest, full_at)

    def _variants(self, names: list[str]) -> dict[str, list[str]]:
        return {n: [n.removeprefix(self.ch.root), self.at.far(n, self.ch.root)] for n in names}

    def _list(self) -> None:
        """Every file below the resources folder. Over SFTP that needs the session, so `read` does it there."""
        if self.at.test_dir:
            top = Path(self.at.test_dir).resolve()
            self._take_list("test_dir", dict.fromkeys(sorted("/" + p.relative_to(top).as_posix() for p in (top / self.at.base).rglob("*") if p.is_file()), ""))
        elif self.feed is not None:
            try:
                rows = panel.inventory(self.feed, self.at.base).get("files") or []
            except panel.PanelError as e:
                self.listed, self.list_error = "panel-error", str(e)
                return
            self._take_list("panel", {str(r.get("path") or ""): f"{r.get('size', '')} {r.get('modified_at', '')}" for r in rows})

    def _take_list(self, source: str, paths: dict[str, str]) -> None:
        self.listed, self.known = source, True
        found = {name: raw for raw in reversed(paths) if (name := to_name(raw, self.at.base, self.ch.root)) and name.startswith(self.ch.root)}
        self.on_server = len(found)
        self.paths = {**{n: found[n] for n in self.names if n in found}, **self.paths}
        known = set(self.under_root)
        self._extra({n: raw for n, raw in found.items() if n not in known}, paths)

    def _extra(self, found: dict[str, str], marks: dict[str, str], only_files: bool = False) -> None:
        """Files the project does not know, without those that belong to the server. An event may name a folder, a listing never does."""
        self.only_there = sorted(n for n in found if not changes.owned(n, self.owned))
        files = [n for n in self.only_there if not only_files or "." in n.rsplit("/", 1)[-1]]
        self.there = {n: marks[found[n]] for n in files if found[n] in marks}
        if self.include_untracked:
            self.included = [n for n in files if not re.search(r'["\\\x00-\x1f]', n)]
            self.names += [n for n in self.included if n not in self.names]
            self.paths = {**{n: found[n] for n in self.included}, **self.paths}

    # ---- the files -------------------------------------------------------------------------------------------------------

    def read(self, size: int) -> dict[str, bytes | None]:
        by_sftp = bool(self.at.test_dir or self.at.cfg.get("target"))
        if not self.names and (self.known or not self.all_files or not by_sftp):
            return {}
        if self.panel and self.panel.get("key") and not self.at.test_dir:
            try:
                if self.list_error:
                    raise panel.PanelError(f"files/list failed: {self.list_error}")
                got = self._over_the_panel()
                self.source = "panel"
                return got
            except panel.PanelError as e:
                self.file_fallback = str(e)
        if not by_sftp:
            raise Unreadable("sync needs a panel key that can list and download files, or an SFTP target"
                             + (f" (panel file read failed: {self.file_fallback})" if self.file_fallback else ""),
                             "save a panel key: fivemforge host connect --panel https://<panel>/server/<id> --panel-key-prompt --base /resources; "
                             "or save an SFTP target: fivemforge host connect user@host --base /resources")
        self.source = "sftp"
        with self.at.open() as remote:
            if self.all_files and not self.known:
                try:
                    self._take_list("sftp", remote.listing(self.at.base))
                except ForgeError as e:
                    self.listed, self.list_error = "sftp-error", str(e)
            got, strange = remote.fetch({n: self.at.far(n, self.ch.root) for n in self.names}, size)
        if strange:
            raise Unreadable("could not read every file over SFTP", "check --base, the account's read rights and the connection", sftp_said=strange[:5])
        return got

    def _over_the_panel(self) -> dict[str, bytes | None]:
        """Small sets in order; a full look with a few workers, so that a clothing pack is not thousands of round trips in a row."""
        def one(n: str) -> bytes | None:
            for path in dict.fromkeys("/" + p.replace("\\", "/").lstrip("/") for p in (self.paths.get(n), self.at.far(n, self.ch.root)) if p):
                data = panel.download_file(self.panel, path)
                if data is not None:
                    return data
            return None

        if len(self.names) <= 24:
            return {n: one(n) for n in self.names}
        with ThreadPoolExecutor(max_workers=8) as pool:
            return dict(zip(self.names, pool.map(one, self.names)))

    # ---- what to say about it ----------------------------------------------------------------------------------------------

    def remember(self, still_open: list[str]) -> None:
        """Save the place in the log, and the files that were seen but are not settled: the log will not name them a second time."""
        state = self.next_state or (self.state if self.state and self.state["pending"] else None)
        if not state:
            return
        log = self.mode == "incremental"
        names = [*still_open, *(self.skipped if log else [])]
        panel.save_cursor(self.at.repo, self.key, {**state, "pending": ["/" + self.at.far(n, self.ch.root).lstrip("/") for n in names],
                                                   "untracked": self.state["untracked"] if log else self.include_untracked})

    @property
    def skipped(self) -> list[str]:
        compared = set(self.names)
        return [n for n in self.only_there if n not in compared]

    def packs(self) -> dict[str, int]:
        out: dict[str, int] = {}
        for n in self.only_there:
            pack = n.removeprefix(self.ch.root).split("/", 1)[0]
            out[pack] = out.get(pack, 0) + 1
        return dict(sorted(out.items()))

    def warning(self) -> str:
        if not self.all_files:
            return ""
        if not self.known:
            return ("server file inventory unavailable" + (f" ({self.list_error})" if self.list_error else "")
                    + "; files that exist only on the server are not seen")
        packs = ", ".join(list(self.packs())[:8])
        if self.skipped:
            return f"{len(self.skipped)} files on the server are not in git and were not compared ({packs}): add --include-untracked, or keep a copy of these folders"
        if self.only_there:
            return f"{len(self.only_there)} files of {packs} were compared but are outside git: keep a copy of these folders until they are committed"
        return ""

    def activity(self) -> dict:
        if self.feed is None:
            return {}
        out = {"used": self.mode == "incremental", "mode": self.mode, "tracked": len(self.everything), "fetched": len(self.names), "pages": self.pages,
               "source": self.source}
        if self.mode == "incremental":
            out.update(entries=self.entries, paths=self.events, cursor=self.state["timestamp"])
        out.update({k: v for k, v in (("fallback", self.fallback), ("file_fallback", self.file_fallback), ("reason", self.reason)) if v})
        if self.fallback and re.search(r"key|401|403|404|needed", self.fallback, re.I):
            out["setup"] = panel.setup_steps(self.feed)
        return out

    def coverage(self, full: bool) -> dict:
        if not self.all_files:
            return {"inventory": "changes", "tracked_files": len(self.names), "complete": None}
        skipped = self.skipped
        out = {"inventory": self.listed, "inventory_known": self.known, "complete": self.known and not skipped, "server_files": self.on_server,
               "tracked_files": len(self.under_root), "server_only_count": len(self.only_there), "included_untracked": len(self.included)}
        if self.only_there:
            out["untracked_packs"] = list(self.packs())
        if full:
            hours = float((self.feed or {}).get("full_hours") or 0)
            out.update(untracked_pack_counts=self.packs(), untracked_packs=list(self.packs()), server_only_files=self.only_there,
                       skipped_changes={"count": len(skipped), "paths": skipped},
                       periodic_full_check={"hours": hours, "last_full_at": (self.state or {}).get("full_at") or "", "due": self.due})
        return out


def _hours(value) -> float:
    try:
        hours = float(value)
    except (TypeError, ValueError) as e:
        raise ForgeError(f"panel full check interval {value!r} is no number", "use hours, for example 24, or 0 to disable it") from e
    if hours < 0:
        raise ForgeError(f"panel full check interval {hours:g} is negative", "use hours, for example 24, or 0 to disable it")
    return hours
