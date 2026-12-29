"""Host panel activity feed (Pterodactyl and Pelican client API) as a change index for full sync scans.

A panel stores file activity from its own file manager, SFTP writes and API calls. Reading the recent
entries lets `server sync --all` fetch only files that changed since the last check instead of every
tracked resource file. The full list/hash scan stays the fallback (no panel, denied key, pruned log)
and runs again periodically.
"""
from __future__ import annotations

import gzip
import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

from ..util import ForgeError, UA, load_json, offline, save_json

PER_PAGE = 100
MAX_PAGES = 100
DEFAULT_FULL_HOURS = 24.0
MAX_FILE_BYTES = 128 * 1024 * 1024
MAX_INVENTORY_FILES = 50000
IGNORE_INVENTORY_DIRS = frozenset({".git", ".fivemforge"})
BROAD_INVENTORY_DIRS = IGNORE_INVENTORY_DIRS | frozenset({"node_modules", "cache", "logs"})
CURSOR_FILE = Path(".fivemforge") / "panel-cursor.json"
KEY_ENVS = ("FIVEMFORGE_PANEL_KEY", "PTERODACTYL_API_KEY", "PELICAN_API_KEY")
PANEL_KEY = re.compile(r"^[A-Za-z0-9._~-]+$")


class PanelError(Exception):
    """A panel request that could not be read; the caller falls back to the full scan."""


# ---- panel settings and addresses ---------------------------------------------------------------

def parse_panel(text: str, server: str = "") -> dict:
    """A panel base URL (or its /server/<id>/activity page) and server short id."""
    raw = str(text or "").strip().rstrip("/")
    parts = urllib.parse.urlsplit(raw)
    if parts.scheme not in ("http", "https") or not parts.netloc:
        raise ForgeError(f"panel address is not a URL: {text!r}",
                         "pass the panel address, for example https://control.example.com or its /server/<id>/activity page")
    found = re.search(r"/server/([A-Za-z0-9._-]+)(?:/activity)?$", parts.path.rstrip("/"))
    if found:
        server = server or found.group(1)
        path = parts.path.rstrip("/")[:found.start()].rstrip("/")
    else:
        path = parts.path.rstrip("/")
    base = urllib.parse.urlunsplit((parts.scheme, parts.netloc, path, "", ""))
    sid = str(server or "").strip().strip("/")
    if sid and not PANEL_KEY.match(sid):
        raise ForgeError(f"panel server id has unexpected characters: {server!r}",
                         "use the short id shown in the panel URL, for example 1a2b3c4d")
    return {"url": base, "server": sid}


def _looks_like_panel(obj) -> bool:
    return isinstance(obj, dict) and any(k in obj for k in ("url", "server", "key", "key_env", "full_hours", "panel_server", "panel_key"))


def raw_fields(cfg) -> dict:
    """Canonical fields from either a nested panel block or flat connection/shared fields."""
    if not isinstance(cfg, dict):
        return {}
    block = cfg.get("panel") if isinstance(cfg.get("panel"), dict) else {}
    out = {}
    url = cfg.get("panel") if isinstance(cfg.get("panel"), str) else block.get("url") or cfg.get("panel_url")
    if url:
        out["url"] = str(url)
    for src in (cfg, block):
        for key, dest in (("panel_server", "server"), ("panel_id", "server"), ("server", "server"), ("server_id", "server"),
                          ("panel_key", "key"), ("key", "key"),
                          ("panel_key_env", "key_env"), ("key_env", "key_env"),
                          ("panel_full_hours", "full_hours"), ("panel_full_every_hours", "full_hours"), ("full_hours", "full_hours")):
            if key in src and src[key] not in (None, ""):
                if dest == "url" and not isinstance(src[key], str):
                    continue
                if dest in out and key in ("server", "key", "key_env", "full_hours") and src is block and out.get(dest) and key in ("server", "key", "key_env", "full_hours"):
                    # flat fields already taken; the nested block fills only what is missing
                    continue
                out[dest] = src[key]
    return out


def _resolve_key(raw: dict, env) -> tuple[str, str]:
    if raw.get("key"):
        return str(raw["key"]), "saved"
    names = []
    if raw.get("key_env"):
        names.append(str(raw["key_env"]))
    names.extend(k for k in KEY_ENVS if k not in names)
    for name in names:
        value = env.get(name)
        if value:
            return str(value), f"environment {name}"
    return "", "missing"


def settings(cfg, *, env=None) -> dict | None:
    """Normalized panel settings from a resolved connection entry or shared block; None when no panel is set."""
    if not isinstance(cfg, dict) or "panel" not in cfg and "panel_key" not in cfg and "panel_server" not in cfg:
        return None
    raw = raw_fields(cfg)
    if not raw.get("url") and not raw.get("server"):
        return None
    env = os.environ if env is None else env
    try:
        parsed = parse_panel(raw.get("url", ""), raw.get("server", ""))
    except ForgeError:
        parsed = {"url": str(raw.get("url") or "").rstrip("/"), "server": str(raw.get("server") or "").strip()}
    key, source = _resolve_key(raw, env)
    hours = DEFAULT_FULL_HOURS
    if raw.get("full_hours") not in (None, ""):
        try:
            hours = max(0.0, float(raw["full_hours"]))
        except (TypeError, ValueError):
            hours = DEFAULT_FULL_HOURS
    return {"url": parsed["url"], "server": parsed["server"], "key": key, "key_source": source, "full_hours": hours}


def cursor_key(panel_cfg: dict, base: str) -> str:
    return f"{str(panel_cfg.get('url') or '').rstrip('/')}|{panel_cfg.get('server') or ''}|{str(base or '').rstrip('/')}"


# ---- activity entries and their file paths ------------------------------------------------------

def _entry(raw) -> dict | None:
    if not isinstance(raw, dict):
        return None
    attrs = raw.get("attributes") if isinstance(raw.get("attributes"), dict) else raw
    entry = {
        "id": str(attrs.get("id") if attrs.get("id") is not None else raw.get("id") or ""),
        "event": str(attrs.get("event") or ""),
        "properties": attrs.get("properties") if isinstance(attrs.get("properties"), dict) else {},
        "timestamp": str(attrs.get("timestamp") or ""),
    }
    return entry


def _parse_ts(text: str) -> datetime:
    raw = str(text or "").strip()
    if raw.endswith("Z"):
        raw = raw[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(raw)
    except ValueError:
        return datetime.min.replace(tzinfo=timezone.utc)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _is_newer(entry: dict, cursor: dict) -> bool:
    a, b = _parse_ts(entry.get("timestamp")), _parse_ts(cursor.get("timestamp"))
    if a != b:
        return a > b
    ids = set(str(x) for x in (cursor.get("ids") or []))
    eid = str(entry.get("id") or "")
    return not (eid and eid in ids)


def _norm_path(value) -> str:
    p = str(value or "").replace("\\", "/").strip()
    if not p:
        return ""
    p = re.sub(r"/+", "/", p)
    if not p.startswith("/"):
        p = "/" + p
    return p.rstrip("/") or "/"


def _join_path(directory, name) -> str:
    name = str(name or "").replace("\\", "/").strip()
    if not name:
        return ""
    if name.startswith("/"):
        return _norm_path(name)
    d = _norm_path(directory) if directory else ""
    if not d or d == "/":
        return _norm_path("/" + name)
    return _norm_path(d + "/" + name)


def _add_path(out: list, value, directory=None) -> None:
    if isinstance(value, str):
        p = _join_path(directory, value) if directory else _norm_path(value)
        if p:
            out.append(p)
    elif isinstance(value, list):
        for item in value:
            _add_path(out, item, directory)
    elif isinstance(value, dict):
        for key in ("from", "to", "path", "file", "name"):
            if value.get(key) not in (None, ""):
                _add_path(out, value[key], directory)


def _paths_for(event: str, props: dict) -> list[str]:
    out: list[str] = []
    directory = props.get("directory") or props.get("root")
    if event.startswith("server:sftp."):
        _add_path(out, props.get("files"), directory)
        _add_path(out, props.get("file"), directory)
        return out
    if event.startswith("server:file."):
        kind = event.split(".", 1)[1]
        if kind in ("write", "copy"):
            f = props.get("file")
            if isinstance(f, str) and f.startswith("/"):
                _add_path(out, f)
            else:
                _add_path(out, f, directory)
            if not f:
                _add_path(out, props.get("files"), directory)
        elif kind in ("upload", "uploaded", "delete", "rename"):
            _add_path(out, props.get("file"), directory)
            _add_path(out, props.get("files"), directory)
        elif kind in ("create-directory", "createfolder"):
            _add_path(out, props.get("name"), directory)
        return out
    # other panel events may still name the file (for example server:file.compress)
    _add_path(out, props.get("file"))
    return out


def extract_paths(entries) -> list[str]:
    """Absolute panel/server paths named by file events in activity entries, deduplicated and sorted."""
    out: set[str] = set()
    for raw in entries or []:
        entry = _entry(raw)
        if not entry:
            continue
        for p in _paths_for(entry["event"], entry["properties"]):
            norm = _norm_path(p)
            if norm and norm != "/":
                out.add(norm)
    return sorted(out)


def _match_paths(paths, candidates: dict[str, list[str]], *, matched_paths: set[str] | None = None) -> tuple[list[str], dict[str, str]]:
    """Match a batch in event order. Optionally collect every normalized event path that hit, including directories."""
    order: dict[str, int] = {}
    for raw in paths or []:
        path = _norm_path(raw)
        if path and path != "/":
            order.setdefault(path, len(order))
    if not order:
        return [], {}

    # A directory event may name any contiguous run of parent segments. Probe
    # the event index once per distinct parent, keeping only the first match
    # for ordering. This avoids storing a descendants list for every ancestor.
    def first_directory(parent: str) -> int:
        first = len(order)
        cuts = [i for i, char in enumerate(parent) if char == "/"] + [len(parent)]
        for i, start in enumerate(cuts):
            for end in cuts[i + 1:]:
                directory = parent[start:end]
                if directory in order:
                    first = min(first, order[directory])
                    if matched_paths is not None:
                        matched_paths.add(directory)
        return first

    files: dict[str, list[str]] = {}
    parents: dict[str, int] = {}
    under: dict[int, list[str]] = {}
    for key, options in candidates.items():
        seen = set()
        first = len(order)
        for value in options or []:
            variant = _norm_path(value)
            if not variant or variant == "/" or variant in seen:
                continue
            seen.add(variant)
            files.setdefault(variant, []).append(key)
            parent = variant.rpartition("/")[0]
            if parent not in parents:
                parents[parent] = first_directory(parent)
            first = min(first, parents[parent])
        if first < len(order):
            under.setdefault(first, []).append(key)

    # Longest complete suffix wins. All aliases at that length precede any
    # descendants of the same event, in the original candidate order.
    found: dict[str, None] = {}
    exact_path: dict[str, str] = {}
    for path, index in order.items():
        start = 0
        while start >= 0:
            keys = files.get(path[start:])
            if keys:
                if matched_paths is not None:
                    matched_paths.add(path)
                for key in keys:
                    found[key] = None
                    # Preserve the prior preference for a longer server prefix.
                    if key not in exact_path or len(path) - 1 > len(exact_path[key]):
                        exact_path[key] = path
                break
            start = path.find("/", start + 1)
        for key in under.get(index, ()):
            found[key] = None
    return list(found), exact_path


def match_paths(paths, candidates: dict[str, list[str]]) -> list[str]:
    """Tracked candidate keys whose remote or inside path matches an activity path.

    A path can carry the server data folder prefix (SFTP events use absolute server paths), the
    remote base prefix (panel file events start at the server root) or a directory prefix from a
    delete/rename/create-directory event. Longest file suffix wins so `a/server.lua` does not
    capture `b/a/server.lua`; directory events take every candidate below them.
    """
    return _match_paths(paths, candidates)[0]


def match_path_map(paths, candidates: dict[str, list[str]]) -> dict[str, str]:
    """The raw activity file path that named each exactly matched candidate (for panel file downloads)."""
    return _match_paths(paths, candidates)[1]


# ---- panel HTTP ---------------------------------------------------------------------------------

def _http_message(code: int) -> str:
    if code == 401:
        return "panel rejected the API key (HTTP 401; create a Client API key under Account > API Credentials)"
    if code == 403:
        return "panel refused activity access (HTTP 403; the Client API key needs activity read permission)"
    if code == 404:
        return "panel or server id not found (HTTP 404)"
    if code == 429:
        return "panel rate limit (HTTP 429)"
    return f"panel answered HTTP {code}"


def _get_json(url: str, key: str, timeout: float = 15) -> dict:
    parts = urllib.parse.urlsplit(url)
    if offline() and parts.hostname not in ("127.0.0.1", "localhost", "::1"):
        raise PanelError("offline mode, activity feed not fetched")
    headers = {"Authorization": f"Bearer {key}", "Accept": "application/json", "User-Agent": UA}
    last: PanelError | None = None
    for attempt in range(2):
        req = urllib.request.Request(url, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                raw = resp.read()
                if resp.headers.get("Content-Encoding") == "gzip":
                    raw = gzip.decompress(raw)
                try:
                    got = json.loads(raw.decode("utf-8"))
                except (UnicodeDecodeError, json.JSONDecodeError):
                    raise PanelError("panel sent a response that is not JSON")
                if not isinstance(got, dict):
                    raise PanelError("panel sent a response without an activity list")
                return got
        except urllib.error.HTTPError as e:
            if e.code in (429, 503) and attempt == 0:
                try:
                    wait = float(e.headers.get("Retry-After", "0") or 0)
                except ValueError:
                    wait = 0.0
                if wait <= 2.0:
                    time.sleep(max(wait, 0.25))
                    continue
            raise PanelError(_http_message(e.code))
        except urllib.error.URLError as e:
            raise PanelError(f"panel unreachable: {e.reason}")
        except TimeoutError:
            raise PanelError("panel request timed out")
    raise last or PanelError("panel request failed")


def _activity_page(endpoint: str, panel_cfg: dict, page: int, timeout: float) -> tuple[list[dict], int]:
    query = urllib.parse.urlencode({"page": page, "per_page": PER_PAGE})
    data = _get_json(endpoint + "?" + query, str(panel_cfg["key"]), timeout)
    raw_entries = data.get("data") if isinstance(data.get("data"), list) else []
    entries = [e for e in (_entry(x) for x in raw_entries) if e]
    meta = data.get("meta") if isinstance(data.get("meta"), dict) else {}
    pag = meta.get("pagination") if isinstance(meta.get("pagination"), dict) else {}
    total_pages = 0
    for key in ("total_pages", "last_page"):
        if pag.get(key):
            try:
                total_pages = max(total_pages, int(pag[key]))
            except (TypeError, ValueError):
                pass
    return entries, total_pages


def _order_of(entries: list[dict]) -> str:
    """asc (Pterodactyl's oldest-first default), desc or mixed/flat."""
    if len(entries) < 2:
        return "flat"
    stamps = [_parse_ts(e["timestamp"]) for e in entries]
    if stamps and stamps[0] != stamps[-1]:
        if all(stamps[i] <= stamps[i + 1] for i in range(len(stamps) - 1)):
            return "asc"
        if all(stamps[i] >= stamps[i + 1] for i in range(len(stamps) - 1)):
            return "desc"
    return "mixed"


def fetch_activity(panel_cfg: dict, cursor: dict | None = None, *, full: bool = False,
                   timeout: float = 15, max_pages: int = MAX_PAGES) -> dict:
    """Read recent activity until the cursor (or only the newest page when full/no cursor).

    Pterodactyl/Pelican return pages oldest to newest (page 1 is oldest, the last page is the
    newest), so a full/new-cursor read jumps to the last page and an incremental read walks from
    the last page back until an entry is not newer than the cursor. A newest-first ordering is
    handled too. Result keys: ok, entries (fetched normalized entries, newest first after
    sorting), newer (entries newer than the cursor), pages (HTTP page reads), newest
    ({"timestamp","ids"} of the newest entry), boundary (the cursor was reached), gap (the log
    starts after the cursor, so entries may have been pruned), reason.
    """
    blank = {"ok": False, "entries": [], "newer": [], "pages": 0, "newest": None,
             "boundary": False, "gap": False, "reason": ""}
    if not isinstance(panel_cfg, dict) or not panel_cfg.get("url") or not panel_cfg.get("server"):
        return {**blank, "reason": "panel address and server id are needed"}
    if not panel_cfg.get("key"):
        return {**blank, "reason": "no panel API key (panel URL and server id are known)"}
    endpoint = (str(panel_cfg["url"]).rstrip("/") + "/api/client/servers/"
                + urllib.parse.quote(str(panel_cfg["server"]), safe="") + "/activity")
    cache: dict[int, tuple[list[dict], int]] = {}
    page_reads = 0
    known_total = 0

    def get_page(number: int) -> tuple[list[dict], int]:
        nonlocal page_reads, known_total
        if number in cache:
            return cache[number]
        entries, total = _activity_page(endpoint, panel_cfg, number, timeout)
        page_reads += 1
        if total:
            known_total = total
        cache[number] = (entries, total or known_total)
        return cache[number]

    try:
        first, first_total = get_page(1)
        if first_total:
            known_total = first_total
        total1 = first_total or known_total
        total1 = total1 or 0
        order = _order_of(first)
        increment = bool(cursor) and not full
        fetched: list[dict] = []
        boundary = False
        exhausted = False

        def add(entries: list[dict]) -> None:
            fetched.extend(entries)

        def find_last_page() -> int:
            if total1:
                return total1
            if len(first) < PER_PAGE:
                return 1
            n = 2
            while n <= max(1, max_pages):
                es, tot = get_page(n)
                if tot:
                    return tot
                if not es:
                    return n - 1
                if len(es) < PER_PAGE:
                    return n
                n += 1
            return max(1, max_pages)

        if not increment:
            if order == "desc":
                add(first)
            elif order == "asc":
                last = find_last_page()
                add(first if last == 1 else get_page(last)[0])
            else:
                last = find_last_page() if len(first) == PER_PAGE else max(1, total1 or 1)
                for p in range(1, last + 1):
                    add(first if p == 1 else get_page(p)[0])
            exhausted = True
        elif not first:
            exhausted = True
        elif order == "asc":
            last = find_last_page()
            page = last
            while page >= 1:
                es = first if page == 1 else get_page(page)[0]
                if es:
                    add(es)
                    if any(not _is_newer(e, cursor) for e in es):
                        boundary = True
                        break
                if page == 1:
                    exhausted = True
                    break
                if page_reads >= max_pages:
                    exhausted = True
                    break
                page -= 1
        elif order == "desc":
            page = 1
            while True:
                es = first if page == 1 else get_page(page)[0]
                if not es:
                    exhausted = True
                    break
                add(es)
                if any(not _is_newer(e, cursor) for e in es):
                    boundary = True
                    break
                tot = known_total or total1
                if tot and page >= tot:
                    exhausted = True
                    break
                if not tot and len(es) < PER_PAGE:
                    exhausted = True
                    break
                if page >= max_pages:
                    exhausted = True
                    break
                page += 1
        else:
            last = find_last_page() if len(first) == PER_PAGE else max(1, total1 or 1)
            for p in range(1, last + 1):
                add(first if p == 1 else get_page(p)[0])
            boundary = any(not _is_newer(e, cursor) for e in fetched)
            exhausted = True
    except PanelError as e:
        return {**blank, "reason": str(e)}

    # Fold repeated pages or overlapping entries; newest first.
    unique: dict[str, dict] = {}
    for e in fetched:
        key = e.get("id") or f"{e.get('timestamp')}|{e.get('event')}|{json.dumps(e.get('properties'), sort_keys=True)}"
        unique.setdefault(key, e)
    fetched = sorted(unique.values(), key=lambda e: (_parse_ts(e["timestamp"]), e.get("id") or ""), reverse=True)
    newest = None
    if fetched:
        top_ts = fetched[0]["timestamp"]
        ids = [e["id"] for e in fetched if e["timestamp"] == top_ts and e["id"]]
        newest = {"timestamp": top_ts, "ids": ids}
    if increment:
        newer = [e for e in fetched if _is_newer(e, cursor)]
        gap = bool(fetched) and not boundary and exhausted
    else:
        newer = list(fetched)
        gap = False
    return {"ok": True, "entries": fetched, "newer": newer, "pages": page_reads, "newest": newest,
            "boundary": boundary, "gap": gap, "reason": ""}


def setup_steps(panel_cfg: dict | None = None) -> list[str]:
    """Exact self-configuration steps shown when a panel key is missing or rejected."""
    url = str((panel_cfg or {}).get("url") or "https://<panel>").rstrip("/")
    sid = str((panel_cfg or {}).get("server") or "<id>")
    return [
        f"Open {url}/server/{sid}/activity, then Account -> API Credentials -> Create API Key; copy the Client API key (usually starts ptlc_).",
        f"Save it hidden: fivemforge server connect --panel {url}/server/{sid}/activity --panel-key-prompt --base /resources "
        f"(or set FIVEMFORGE_PANEL_KEY and add --panel-key-env FIVEMFORGE_PANEL_KEY). No SFTP user@host is needed when the key can use files/list and files/download.",
        f"The key stays in git-ignored .fivemforge/connections.json and is never printed; validate with "
        f"GET {url}/api/client/servers/{sid}/activity?per_page=1 and files/list?directory=/ using Authorization: Bearer <key>, "
        f"or run fivemforge server connect again: panel_full_scan ready means first and periodic full scans use the panel only.",
        "Git baseline once (server sync needs a commit and a tag for --since): git init && git add -A && "
        "git commit -m \"baseline before panel sync\" && git tag live; then run fivemforge server sync --all --dry-run "
        "(the live shared-server awareness pass), read awareness, prerequisites and coverage, and keep update archives for folders still listed as untracked packs. "
        "SFTP is only the fallback when the panel cannot list or read files; server sync --all --no-activity forces a full read (panel files/list when the key works, else SFTP).",
    ]


def check(panel_cfg: dict, timeout: float = 8) -> dict:
    """Cheap probes: one activity entry and one files/list of the server root; failures carry setup steps."""
    if not isinstance(panel_cfg, dict) or not panel_cfg.get("url") or not panel_cfg.get("server"):
        return {"ok": False, "reason": "panel address and server id are needed", "setup": setup_steps(panel_cfg),
                "full_scan": False, "full_scan_method": "files/list+files/download", "full_scan_reason": "panel address and server id are needed"}
    if not panel_cfg.get("key"):
        return {"ok": False, "reason": "no panel API key", "setup": setup_steps(panel_cfg),
                "full_scan": False, "full_scan_method": "files/list+files/download", "full_scan_reason": "no panel API key"}
    endpoint = (str(panel_cfg["url"]).rstrip("/") + "/api/client/servers/"
                + urllib.parse.quote(str(panel_cfg["server"]), safe="") + "/activity"
                + "?" + urllib.parse.urlencode({"page": 1, "per_page": 1}))
    try:
        data = _get_json(endpoint, str(panel_cfg["key"]), timeout)
    except PanelError as e:
        return {"ok": False, "reason": str(e), "setup": setup_steps(panel_cfg),
                "full_scan": False, "full_scan_method": "files/list+files/download", "full_scan_reason": str(e)}
    entries = data.get("data") if isinstance(data.get("data"), list) else []
    full_scan = False
    full_scan_reason = ""
    try:
        list_dir(panel_cfg, "/", timeout)
        full_scan = True
    except PanelError as e:
        full_scan_reason = str(e)
    out = {"ok": True, "status": 200, "entries": len(entries), "full_scan": full_scan,
           "full_scan_method": "files/list+files/download", "full_scan_reason": full_scan_reason}
    if not full_scan:
        out["setup"] = setup_steps(panel_cfg)
    return out


def list_dir(panel_cfg: dict, directory: str = "/", timeout: float = 15) -> list[dict]:
    """One panel files/list page: normalized file and directory entries with server paths."""
    if not isinstance(panel_cfg, dict) or not panel_cfg.get("url") or not panel_cfg.get("server"):
        raise PanelError("panel address and server id are needed to list files")
    if not panel_cfg.get("key"):
        raise PanelError("panel API key is needed to list files")
    clean = "/" + str(directory or "/").replace("\\", "/").lstrip("/")
    if clean != "/":
        clean = clean.rstrip("/") or "/"
    endpoint = (str(panel_cfg["url"]).rstrip("/") + "/api/client/servers/"
                + urllib.parse.quote(str(panel_cfg["server"]), safe="") + "/files/list?directory="
                + urllib.parse.quote(clean, safe="/"))
    data = _get_json(endpoint, str(panel_cfg["key"]), timeout)
    raw = data.get("data") if isinstance(data.get("data"), list) else []
    out: list[dict] = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        attrs = item.get("attributes") if isinstance(item.get("attributes"), dict) else item
        name = str(attrs.get("name") or "").strip("/")
        if not name or name in (".", "..") or "/" in name:
            continue
        is_file = attrs.get("is_file")
        if is_file is None:
            mode = str(attrs.get("mode") or "")
            mimetype = str(attrs.get("mimetype") or "")
            is_file = not (mode.startswith("d") or mimetype == "inode/directory")
        size = 0
        if attrs.get("size") not in (None, ""):
            try:
                size = max(0, int(attrs["size"]))
            except (TypeError, ValueError):
                size = 0
        path = (clean.rstrip("/") + "/" + name) if clean != "/" else "/" + name
        out.append({"name": name, "path": path, "is_file": bool(is_file), "size": size,
                    "modified_at": str(attrs.get("modified_at") or ""), "mimetype": str(attrs.get("mimetype") or "")})
    return out


def walk_files(panel_cfg: dict, root: str = "/resources", timeout: float = 15,
               max_files: int = MAX_INVENTORY_FILES, ignore_dirs=IGNORE_INVENTORY_DIRS) -> list[dict]:
    """Every file below root through recursive files/list; raises PanelError instead of cutting the list."""
    start = "/" + str(root or "/").replace("\\", "/").lstrip("/")
    if start != "/":
        start = start.rstrip("/") or "/"
    files: list[dict] = []
    stack = [start]
    seen: set[str] = set()
    while stack:
        directory = stack.pop()
        if directory in seen:
            continue
        seen.add(directory)
        for item in list_dir(panel_cfg, directory, timeout):
            if item["is_file"]:
                files.append(item)
                if len(files) > max_files:
                    raise PanelError(f"panel file list has more than {max_files} files under {start}")
            elif item["name"] not in ignore_dirs:
                stack.append(item["path"])
    return files


def inventory(panel_cfg: dict, base: str = "/resources", timeout: float = 15) -> dict:
    """Recursive server file list for coverage: starts at base, falls back to the server root on a missing base."""
    clean = "/" + str(base or "").replace("\\", "/").lstrip("/")
    if clean != "/":
        clean = clean.rstrip("/") or "/"
    root = clean or "/"
    def _norm(items) -> list[dict]:
        return [item if isinstance(item, dict) else {"path": str(item), "is_file": True, "size": 0} for item in (items or [])]

    try:
        return {"root": root, "files": _norm(walk_files(panel_cfg, root, timeout=timeout,
                                                        ignore_dirs=IGNORE_INVENTORY_DIRS if root != "/" else BROAD_INVENTORY_DIRS))}
    except PanelError as first:
        if root == "/" or "HTTP 404" not in str(first):
            raise
        return {"root": "/", "files": _norm(walk_files(panel_cfg, "/", timeout=timeout, ignore_dirs=BROAD_INVENTORY_DIRS))}


def server_state(panel_cfg: dict, timeout: float = 5) -> dict:
    """Best-effort server state for the awareness pass; never raises and never blocks a sync."""
    out = {"state": "unknown", "running": None, "reason": ""}
    if not isinstance(panel_cfg, dict) or not panel_cfg.get("url") or not panel_cfg.get("server"):
        out["reason"] = "panel address and server id are needed"
        return out
    if not panel_cfg.get("key"):
        out["reason"] = "no panel API key"
        return out
    endpoint = (str(panel_cfg["url"]).rstrip("/") + "/api/client/servers/"
                + urllib.parse.quote(str(panel_cfg["server"]), safe="") + "/resources")
    try:
        data = _get_json(endpoint, str(panel_cfg["key"]), timeout)
        attrs = data.get("attributes") if isinstance(data, dict) else None
        attrs = attrs if isinstance(attrs, dict) else (data if isinstance(data, dict) else {})
        state = str(attrs.get("current_state") or attrs.get("status") or "").strip().lower()
        if state:
            out["state"] = state
            out["running"] = state == "running"
            out["suspended"] = bool(attrs.get("is_suspended"))
            return out
        out["reason"] = "panel answer had no current_state"
    except Exception as e:  # noqa: BLE001 - awareness must never break a sync
        out["reason"] = str(e)[:200]
    return out


def _file_endpoint(panel_cfg: dict) -> str:
    return (str(panel_cfg.get("url") or "").rstrip("/") + "/api/client/servers/"
            + urllib.parse.quote(str(panel_cfg.get("server") or ""), safe="") + "/files/download")


def download_file(panel_cfg: dict, path: str, timeout: float = 20, max_bytes: int = MAX_FILE_BYTES) -> bytes | None:
    """Bytes of one server file through GET /files/download, following attributes.url without the API key.

    Returns None when the panel answers 404 for the file (missing on the server); auth, rate-limit,
    network, oversized-file and signed-URL failures raise PanelError so the caller can fall back to SFTP.
    """
    if not isinstance(panel_cfg, dict) or not panel_cfg.get("url") or not panel_cfg.get("server") or not panel_cfg.get("key"):
        raise PanelError("panel address, server id and API key are needed to download files")
    clean = str(path or "").replace("\\", "/")
    if not clean.startswith("/"):
        clean = "/" + clean
    url = _file_endpoint(panel_cfg) + "?file=" + urllib.parse.quote(clean, safe="/")
    try:
        data = _get_json(url, str(panel_cfg["key"]), timeout)
    except PanelError as e:
        if "HTTP 404" in str(e):
            return None
        raise
    attrs = data.get("attributes") if isinstance(data.get("attributes"), dict) else data
    signed = attrs.get("url") if isinstance(attrs, dict) else None
    if not isinstance(signed, str) or not signed:
        raise PanelError("panel sent no file download URL")
    if urllib.parse.urlsplit(signed).scheme not in ("http", "https"):
        raise PanelError("panel sent an invalid file download URL")
    req = urllib.request.Request(signed, headers={"User-Agent": UA, "Accept": "*/*"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read(max_bytes + 1)
            if resp.headers.get("Content-Encoding") == "gzip":
                try:
                    raw = gzip.decompress(raw)
                except (OSError, EOFError) as e:
                    raise PanelError(f"signed download for {clean} returned bad gzip: {e}") from e
            if len(raw) > max_bytes:
                raise PanelError(f"file {clean} is larger than {max_bytes} bytes")
            return raw
    except urllib.error.HTTPError as e:
        raise PanelError(f"download link answered HTTP {e.code}")
    except urllib.error.URLError as e:
        raise PanelError(f"download link unreachable: {e.reason}")
    except TimeoutError:
        raise PanelError("download link timed out")


# ---- cursor file --------------------------------------------------------------------------------

def _cursor_path(repo: Path) -> Path:
    return Path(repo) / CURSOR_FILE


def load_cursor(repo: Path, key: str) -> dict | None:
    try:
        data = load_json(_cursor_path(repo))
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict) or not isinstance(data.get("cursors"), dict):
        return None
    got = data["cursors"].get(key)
    if not isinstance(got, dict) or not got.get("timestamp"):
        return None
    return {"timestamp": str(got.get("timestamp") or ""),
            "ids": [str(x) for x in (got.get("ids") or []) if x],
            "full_at": str(got.get("full_at") or ""),
            "updated_at": str(got.get("updated_at") or ""),
            "pending": [str(x) for x in (got.get("pending") or []) if x],
            "untracked": bool(got.get("untracked"))}


def save_cursor(repo: Path, key: str, state: dict) -> None:
    path = _cursor_path(repo)
    data = {}
    try:
        if path.is_file():
            loaded = load_json(path)
            if isinstance(loaded, dict) and isinstance(loaded.get("cursors"), dict):
                data = loaded
    except (OSError, ValueError):
        data = {}
    data.setdefault("cursors", {})[key] = {
        "timestamp": str(state.get("timestamp") or ""),
        "ids": [str(x) for x in (state.get("ids") or []) if x],
        "full_at": str(state.get("full_at") or ""),
        "updated_at": str(state.get("updated_at") or state.get("full_at") or ""),
        "pending": sorted({str(x) for x in (state.get("pending") or []) if x}),  # server files seen but not taken over: the next read asks for them again
        "untracked": bool(state.get("untracked")),  # the last full read compared files outside git, too
    }
    try:
        save_json(path, data, indent=1)
    except OSError:
        pass


def newest_cursor(entries, *, full_at: str = "") -> dict | None:
    """Cursor state for the newest of these entries (timestamp plus ids at that timestamp)."""
    items = []
    for raw in entries or []:
        got = _entry(raw)
        if got and got.get("timestamp"):
            items.append(got)
    if not items:
        return None
    top = max(items, key=lambda e: (_parse_ts(e["timestamp"]), e.get("id") or ""))
    ts = top["timestamp"]
    return {"timestamp": ts, "ids": [str(e.get("id") or "") for e in items if e.get("timestamp") == ts and e.get("id")],
            "full_at": full_at, "updated_at": full_at}


def now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()
