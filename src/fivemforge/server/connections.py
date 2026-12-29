"""Named SFTP connections for a server project.

Each project keeps its own logins under `.fivemforge/connections.json` (beside the other local state, never committed):
one entry per server or owner a developer works on, with the SFTP account name, host, port, remote resources
folder and optional /dynamic.json address. `server connect` fills what it can from the address, the shared
`sftp` block of `.fivemforge.json`, `~/.ssh/config` and the account this PC is logged in as.
"""
from __future__ import annotations

import fnmatch
import getpass
import os
import re
from pathlib import Path

from ..util import ForgeError, load_json, read_text, save_json
from . import panel as panel_mod

FILE = Path(".fivemforge") / "connections.json"


def _path(repo: Path) -> Path:
    return repo / FILE


def _ssh_file() -> Path:
    override = os.environ.get("FIVEMFORGE_SSH_CONFIG")
    return Path(override) if override else Path.home() / ".ssh" / "config"


def _ssh_values(host: str) -> dict:
    """User, port and real hostname from ~/.ssh/config for this host or alias. Wildcards fill defaults too."""
    path = _ssh_file()
    try:
        text = read_text(path) if path.is_file() else ""
    except OSError:
        return {}
    blocks: list[dict] = []
    cur = None
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        m = re.match(r"([A-Za-z]+)\s*(?:=\s*|\s+)(.*)$", line)
        if not m:
            continue
        key, value = m.group(1).lower(), m.group(2).strip().strip('"')
        if key == "host":
            cur = {"patterns": value.split(), "values": {}}
            blocks.append(cur)
        elif cur is not None and key in ("hostname", "user", "port"):
            cur["values"].setdefault(key, value)
    found: dict = {}
    exact = False
    for block in blocks:
        pats = [p for p in block["patterns"] if not p.startswith("!")]
        negs = [p[1:] for p in block["patterns"] if p.startswith("!")]
        if any(fnmatch.fnmatchcase(host.lower(), n.lower()) for n in negs):
            continue
        if any(fnmatch.fnmatchcase(host.lower(), p.lower()) for p in pats):
            for k, v in block["values"].items():
                found.setdefault(k, v)
            if any(p.lower() == host.lower() for p in pats):
                exact = True
    out: dict = {}
    if exact:
        out["alias"] = host
    if found.get("hostname"):
        out["hostname"] = found["hostname"]
    if found.get("user"):
        out["user"] = found["user"]
    if found.get("port", "").isdigit():
        out["port"] = int(found["port"])
    return out


_ADDRESS = re.compile(r"^(?:(?P<user>[^@\s]+)@)?(?P<host>\[[^\]]+\]|[^:\s]+)(?::(?P<port>\d{1,5}))?$")


def parse_address(text: str) -> dict:
    m = _ADDRESS.match(text.strip())
    if not m:
        raise ForgeError(f"{text!r} is no SFTP address", "write user@host[:port] or host[:port], or give --host and --user")
    port = int(m["port"]) if m["port"] else None
    if port is not None and not 1 <= port <= 65535:
        raise ForgeError(f"{text!r}: port {port} is out of range", "use 1 to 65535, usually 22")
    return {"user": m["user"] or "", "host": m["host"].strip("[]"), "port": port}


def _shared(repo: Path) -> tuple[dict, dict]:
    """(single shared sftp entry or {}, named profiles) from `.fivemforge.json`."""
    p = repo / ".fivemforge.json"
    if not p.is_file():
        return {}, {}
    try:
        data = load_json(p)
    except (ValueError, OSError) as e:
        raise ForgeError(f".fivemforge.json cannot be read: {e}", "repair it first; it also holds the shared sftp settings") from e
    s = data.get("sftp") if isinstance(data, dict) else None
    if isinstance(s, str):
        return {"address": s}, {}
    if isinstance(s, dict):
        if any(isinstance(v, dict) for v in s.values()):
            return {}, {k: dict(v) for k, v in s.items() if isinstance(v, dict)}
        return dict(s), {}
    return {}, {}


def read(repo: Path) -> dict:
    p = _path(repo)
    if not p.is_file():
        return {"active": "", "connections": {}}
    try:
        data = load_json(p)
    except (ValueError, OSError) as e:
        raise ForgeError(f"{p} cannot be read: {e}", "run fivemforge server connect again, or delete this file and add the connection back") from e
    if not isinstance(data, dict) or not isinstance(data.get("connections"), dict):
        raise ForgeError(f"{p} holds no connections object", 'expected {"active": "prod", "connections": {"prod": {"host": "...", "user": "...", "base": "/resources"}}}')
    data.setdefault("active", "")
    return data


def write(repo: Path, data: dict) -> Path:
    p = _path(repo)
    p.parent.mkdir(parents=True, exist_ok=True)
    ignore = p.parent / ".gitignore"
    if not ignore.is_file():
        ignore.write_text("*\n", encoding="utf-8")
    save_json(p, data, indent=2)
    return p


def _clean_base(base: str) -> str:
    b = re.sub(r"/{2,}", "/", base.replace("\\", "/")).rstrip("/") or "/"
    if re.match(r"[A-Za-z]:/", b):
        raise ForgeError(f"base {b} is a folder of this PC", "write /resources (or //resources in Git Bash) for the remote folder")
    if ".." in b.split("/") or re.search(r'[\"\x00-\x1f]', b):
        raise ForgeError(f"invalid base {base!r}", "name the remote resources folder, for example /resources")
    return b


def _check_info(url: str) -> None:
    if url and not re.match(r"https?://[^/\s]+", url, re.IGNORECASE):
        raise ForgeError(f"--info {url} is no web address", "--info http://<address>:30120/dynamic.json")


def _auto_name(host: str, user: str, taken: dict, explicit: bool) -> str:
    stem = re.sub(r"[^A-Za-z0-9._-]+", "-", host).strip("-.") or "server"
    if stem not in taken:
        return stem
    same = taken[stem]
    if same.get("host") == host and same.get("user", "") in ("", user):
        return stem
    alt = re.sub(r"[^A-Za-z0-9._-]+", "-", f"{user}-{host}").strip("-.") or "server"
    if alt not in taken or (taken[alt].get("host") == host and taken[alt].get("user") == user):
        return alt
    if explicit:
        return stem
    n = 2
    while f"{alt}-{n}" in taken:
        n += 1
    return f"{alt}-{n}"


def connect(repo_dir, target: str = "", *, user: str = "", host: str = "", port: int | None = None, base: str = "",
            info: str = "", name: str = "", default: bool = False, note: str = "",
            panel: str = "", panel_server: str = "", panel_key: str = "", panel_key_env: str = "",
            panel_key_prompt: bool = False, panel_full_hours: float | None = None) -> dict:
    """Save one connection from an address or shared settings; fills account, port and base from what is known."""
    repo = Path(repo_dir).resolve()
    data = read(repo)
    conns: dict = data["connections"]
    single, profiles = _shared(repo)
    chosen: dict = {}
    given_name = ""
    origin = "argument"
    shared_single = dict(single)
    if shared_single.get("address"):
        shared_single.update({k: v for k, v in parse_address(shared_single.pop("address")).items() if v})
    shared_defaults = ("base", "info", "note", "panel", "panel_server", "panel_key", "panel_key_env", "panel_full_hours")
    if host:
        parsed = parse_address(host)
        chosen = {**{k: shared_single[k] for k in shared_defaults if shared_single.get(k)},
                  **{k: v for k, v in parsed.items() if v}}
        origin = "address"
    elif target and target in profiles:
        chosen, given_name, origin = dict(profiles[target]), target, "project"
    elif target:
        parsed = parse_address(target)
        chosen = {**{k: shared_single[k] for k in shared_defaults if shared_single.get(k)},
                  **{k: v for k, v in parsed.items() if v}}
        origin = "address"
    elif name and name in profiles:
        chosen, given_name, origin = dict(profiles[name]), name, "project"
    elif single:
        chosen, origin = shared_single, "project"
    elif len(profiles) == 1:
        given_name = next(iter(profiles))
        chosen, origin = dict(profiles[given_name]), "project"
    elif panel or panel_server:
        chosen, origin = {}, "panel"
    else:
        raise ForgeError(
            "name the SFTP server to connect to, or pass --panel <url>",
            "fivemforge server connect user@host --base /resources, or fivemforge server connect --panel https://<panel>/server/<id>/activity --panel-key-prompt --base /resources, or put a shared \"sftp\" block in .fivemforge.json",
        )
    if chosen.get("address"):
        p = parse_address(chosen.pop("address"))
        for k, v in p.items():
            if v and not chosen.get(k):
                chosen[k] = v
    if user:
        chosen["user"] = user
    if port is not None:
        chosen["port"] = port
    if base:
        chosen["base"] = base
    if info:
        chosen["info"] = info
    if note:
        chosen["note"] = note
    panel_raw = panel_mod.raw_fields(chosen)
    if panel_raw.get("url") and not panel_raw.get("server"):
        parsed_panel = panel_mod.parse_panel(str(panel_raw["url"]))
        panel_raw["url"] = parsed_panel["url"]
        if parsed_panel["server"]:
            panel_raw["server"] = parsed_panel["server"]
    if panel:
        parsed_panel = panel_mod.parse_panel(panel, panel_server or str(panel_raw.get("server") or ""))
        panel_raw["url"] = parsed_panel["url"]
        if parsed_panel["server"]:
            panel_raw["server"] = parsed_panel["server"]
    if panel_server:
        if not panel_raw.get("url"):
            raise ForgeError("the panel server id needs the panel address",
                             "pass --panel https://control.example or the panel's /server/<id>/activity page")
        parsed_panel = panel_mod.parse_panel(str(panel_raw["url"]), panel_server)
        panel_raw["url"], panel_raw["server"] = parsed_panel["url"], parsed_panel["server"]
    if panel_key_prompt and not panel_key:
        panel_key = getpass.getpass("Panel Client API key (hidden): ").strip()
    if panel_key:
        panel_raw["key"] = panel_key
    if panel_key_env:
        panel_raw["key_env"] = panel_key_env
    if panel_full_hours is not None:
        try:
            hours = float(panel_full_hours)
        except (TypeError, ValueError) as e:
            raise ForgeError(f"panel full check interval {panel_full_hours!r} is no number", "use hours, for example 24, or 0 to disable it") from e
        if hours < 0:
            raise ForgeError(f"panel full check interval {hours:g} is negative", "use hours, for example 24, or 0 to disable it")
        panel_raw["full_hours"] = hours
    if panel_raw.get("url") or panel_raw.get("server"):
        if not panel_raw.get("url"):
            raise ForgeError("the panel server id needs the panel address",
                             "pass --panel https://control.example or the panel's /server/<id>/activity page")
        if not panel_raw.get("server"):
            raise ForgeError(f"the panel address {panel_raw['url']!r} has no server short id",
                             "pass --panel-server <id> (the id in the panel URL /server/<id>) or the full activity URL")
    elif panel_raw.get("key") or panel_raw.get("key_env"):
        raise ForgeError("the panel API key needs a panel address and server short id",
                         "also pass --panel https://control.example and --panel-server <id>")
    h = str(chosen.get("host") or "").strip()
    panel_ready = bool(panel_raw.get("url") and panel_raw.get("server"))
    if not h and not panel_ready:
        raise ForgeError("the connection has no host", "fivemforge server connect user@host --base /resources, or pass --panel <url> --panel-key-prompt --base /resources for a panel-only connection")
    ssh = _ssh_values(h) if h else {}
    real_host = ssh.get("hostname") or h
    who = str(chosen.get("user") or ssh.get("user") or (getpass.getuser() if h else ""))
    try:
        p_num = int(chosen.get("port") or ssh.get("port") or 22)
    except (TypeError, ValueError) as e:
        raise ForgeError(f"port {chosen.get('port')!r} is no number", "use the SSH port of the host, usually 22") from e
    if not 1 <= p_num <= 65535:
        raise ForgeError(f"port {p_num} is out of range", "use 1 to 65535, usually 22")
    b = _clean_base(str(chosen.get("base") or "/resources"))
    had_base = bool(chosen.get("base"))
    url = str(chosen.get("info") or "")
    _check_info(url)
    explicit = bool(name or given_name)
    nm = (name or given_name).strip()
    if not nm and h:
        for n, e in conns.items():
            if e.get("host") == h and e.get("user") == who and int(e.get("port", 22)) == p_num:
                nm = n
                break
    if not nm:
        if h:
            nm = _auto_name(h, who, conns, explicit)
        else:
            stem = "panel-" + re.sub(r"[^A-Za-z0-9._-]+", "-", str(panel_raw.get("server") or "server")).strip("-.") or "panel-server"
            taken = conns.get(stem)
            if taken is None or (taken.get("panel") == panel_raw.get("url") and taken.get("panel_server") == panel_raw.get("server")):
                nm = stem
            else:
                n = 2
                while f"{stem}-{n}" in conns:
                    n += 1
                nm = f"{stem}-{n}"
    prior_active = data.get("active") or ""
    entry = {"base": b}
    if h:
        entry.update({"host": h, "user": who, "port": p_num})
    if h and real_host != h:
        entry["hostname"] = real_host
    if url:
        entry["info"] = url
    if chosen.get("note"):
        entry["note"] = str(chosen["note"])
    panel_saved = bool(panel_raw.get("url"))
    if panel_saved:
        entry["panel"] = str(panel_raw["url"])
        entry["panel_server"] = str(panel_raw["server"])
        if panel_raw.get("key"):
            entry["panel_key"] = str(panel_raw["key"])
        if panel_raw.get("key_env"):
            entry["panel_key_env"] = str(panel_raw["key_env"])
        if panel_raw.get("full_hours") not in (None, ""):
            entry["panel_full_hours"] = float(panel_raw["full_hours"])
    conns[nm] = entry
    if default or not prior_active or prior_active not in conns:
        data["active"] = nm
    path = write(repo, data)
    out = {
        "ok": True,
        "connection": nm,
        "active": data["active"],
        "target": f"{who}@{h}" if h else "",
        "host": h,
        "user": who,
        "port": p_num,
        "base": b,
        "saved": str(path),
        "notes": ["Keep .fivemforge/ out of git: this file is this PC's login, not a shared secret."],
    }
    if h and real_host != h:
        out["hostname"] = real_host
    if url:
        out["info"] = url
    if entry.get("note"):
        out["note"] = entry["note"]
    panel_full_ready = False
    panel_key_ready = False
    if panel_saved:
        out["panel"] = entry["panel"]
        out["panel_server"] = entry["panel_server"]
        out["panel_key_saved"] = bool(entry.get("panel_key"))
        if entry.get("panel_key_env"):
            out["panel_key_env"] = entry["panel_key_env"]
        if entry.get("panel_full_hours") is not None:
            out["panel_full_hours"] = entry["panel_full_hours"]
        if not entry.get("panel_key") and not entry.get("panel_key_env"):
            out.setdefault("notes", []).append(
                "no panel API key saved: set FIVEMFORGE_PANEL_KEY (or PTERODACTYL_API_KEY), or reconnect with --panel-key-prompt / --panel-key / --panel-key-env; full scans read every file until then")
        else:
            out.setdefault("notes", []).append(
                "sync --all reads the panel activity feed first and fetches only changed files; the full scan still runs when the feed is unavailable or older than the periodic check")
        pset = panel_mod.settings({"panel": {
            "url": entry["panel"], "server": entry["panel_server"], "key": entry.get("panel_key", ""),
            "key_env": entry.get("panel_key_env", ""), "full_hours": entry.get("panel_full_hours", panel_mod.DEFAULT_FULL_HOURS),
        }})
        if pset is not None:
            panel_key_ready = bool(pset.get("key"))
            checked = panel_mod.check(pset)
            out["panel_check"] = {k: v for k, v in checked.items() if k != "setup"}
            panel_full_ready = bool(checked.get("full_scan"))
            out["panel_full_scan"] = {"ready": panel_full_ready,
                                      "method": checked.get("full_scan_method") or "files/list+files/download"}
            if checked.get("full_scan_reason"):
                out["panel_full_scan"]["reason"] = checked["full_scan_reason"]
            if not checked.get("ok") or not panel_full_ready:
                if checked.get("setup"):
                    out["panel_setup"] = checked["setup"]
                if not checked.get("ok"):
                    out.setdefault("notes", []).append(
                        f"panel activity unavailable ({checked.get('reason')}); server sync --all --no-activity reads every file over SFTP until it works")
                elif panel_full_ready is False:
                    out.setdefault("notes", []).append(
                        f"panel key reads activity but files/list failed ({checked.get('full_scan_reason')}); full scans need an SFTP target until it works")
            elif not h:
                out.setdefault("notes", []).append(
                    "panel-only connection: no SFTP target saved; server sync --all uses files/list + files/download for first and periodic full scans and falls back to SFTP only when a target exists")
    from . import changes as changes_mod
    git_repo = commit_ok = baseline_ok = False
    try:
        changes_mod.git(repo, "rev-parse", "--is-inside-work-tree")
        git_repo = True
    except ForgeError:
        pass
    if git_repo:
        try:
            changes_mod.git(repo, "rev-parse", "--verify", "HEAD^{commit}")
            commit_ok = True
        except ForgeError:
            pass
        if commit_ok:
            try:
                changes_mod.git(repo, "rev-parse", "--verify", "live^{commit}")
                baseline_ok = True
            except ForgeError:
                pass
    missing_prereq = []
    if not git_repo:
        missing_prereq.append("git_repo")
    if git_repo and not commit_ok:
        missing_prereq.append("commit")
    if git_repo and commit_ok and not baseline_ok:
        missing_prereq.append("baseline_ref")
    if not (panel_key_ready or h):
        missing_prereq.append("panel_key or sftp_target")
    prereq = {
        "git_repo": git_repo, "commit": commit_ok, "baseline_ref": baseline_ok, "since": "live",
        "panel_key": panel_key_ready, "panel_full_scan": panel_full_ready,
        "sftp_target": bool(h), "file_sources": [name for name, ok in (("panel", panel_key_ready), ("sftp", bool(h))) if ok],
        "ready": not missing_prereq, "missing": missing_prereq,
    }
    out["prerequisites"] = prereq
    if not (git_repo and commit_ok and baseline_ok):
        out["migration"] = [
            "one-time baseline in the server folder: git init && git add -A && git commit -m \"baseline before panel sync\" && git tag live",
            "run fivemforge server sync --all --dry-run (the awareness pass) and read awareness, prerequisites and coverage (untracked packs) before retiring any update archive",
            "keep update archives for folders coverage reports as untracked or server-only until they are tracked (or rerun with --include-untracked)",
        ]
    if origin == "project":
        out["from"] = ".fivemforge.json sftp"
    if h and not (str(chosen.get("user") or "") or ssh.get("user")):
        out.setdefault("notes", []).append(f"user {who!r} came from this PC's account; pass --user to change it")
    if not had_base:
        out.setdefault("notes", []).append("base /resources was assumed; pass --base if the SFTP login starts there")
    out["next"] = (f"fivemforge server push --server {repo} --dry-run" if repo != Path.cwd().resolve() else "fivemforge server push --dry-run") \
        if h else ("fivemforge server sync --all --dry-run --server " + str(repo) if repo != Path.cwd().resolve() else "fivemforge server sync --all --dry-run")
    return out


def _panel_listing(entry: dict) -> dict:
    raw = panel_mod.raw_fields(entry)
    if not raw.get("url"):
        return {}
    out = {"panel": raw["url"], "panel_server": raw.get("server", ""), "panel_key_saved": bool(raw.get("key"))}
    if raw.get("key_env"):
        out["panel_key_env"] = raw["key_env"]
    if raw.get("full_hours") not in (None, ""):
        try:
            out["panel_full_hours"] = float(raw["full_hours"])
        except (TypeError, ValueError):
            pass
    return out


def listing(repo_dir) -> dict:
    repo = Path(repo_dir).resolve()
    data = read(repo)
    rows = [
        {"name": n, "active": n == data.get("active"), "user": e.get("user", ""), "host": e.get("host", ""),
         "port": e.get("port", 22), "base": e.get("base", ""), **({"hostname": e["hostname"]} if e.get("hostname") else {}),
         **({"info": e["info"]} if e.get("info") else {}),
         **({"note": e["note"]} if e.get("note") else {}), **_panel_listing(e)}
        for n, e in sorted(data["connections"].items())
    ]
    out: dict = {"ok": True, "connections": rows, "active": data.get("active") or "", "saved": str(_path(repo))}
    if rows:
        out["next"] = f"fivemforge server push {'--server ' + str(repo) + ' ' if repo != Path.cwd().resolve() else ''}--dry-run"
    else:
        out.update(note="no saved SFTP connection for this project",
                   next="fivemforge server connect user@host --base /resources")
    return out


def disconnect(repo_dir, name: str) -> dict:
    repo = Path(repo_dir).resolve()
    data = read(repo)
    if name not in data["connections"]:
        raise ForgeError(f"no saved connection {name!r}", f"saved: {', '.join(sorted(data['connections'])) or 'none'}",
                         next="fivemforge server connections")
    data["connections"].pop(name)
    if data.get("active") == name:
        data["active"] = min(data["connections"]) if data["connections"] else ""
    write(repo, data)
    return {"ok": True, "removed": name, "active": data.get("active") or "", "connections": sorted(data["connections"])}


def resolve(repo_dir, word: str = "", *, base: str = "", info: str = "", port: int | None = None,
            allow_missing: bool = False) -> dict:
    """The SFTP details a push, sync or mailbox command uses: a saved name, an address, the active connection, or a shared block."""
    repo = Path(repo_dir).resolve()
    data = read(repo)
    conns: dict = data["connections"]
    single, profiles = _shared(repo)
    single = dict(single)
    if single.get("address"):
        p = parse_address(single.pop("address"))
        for k, v in p.items():
            if v and not single.get(k):
                single[k] = v
    name, entry, source = "", {}, "none"
    if word and word in conns:
        name, entry, source = word, dict(conns[word]), "saved"
    elif word and word in profiles:
        entry, source = dict(profiles[word]), "project"
    elif word:
        p = parse_address(word)
        defaults = {k: single[k] for k in ("base", "info", "note") if single.get(k)}
        entry, source = {**defaults, **{k: v for k, v in p.items() if v}}, "address"
        # the same target saved before keeps its base/info, also when written as an address again
        for n, e in conns.items():
            if e.get("host") == p["host"] and (not p["user"] or e.get("user") == p["user"]) and (p["port"] is None or e.get("port", 22) == p["port"]):
                merged = dict(e)
                merged.update({k: v for k, v in p.items() if v})
                entry, name, source = merged, n, "address"
                break
    elif data.get("active") in conns:
        name, entry, source = data["active"], dict(conns[data["active"]]), "active"
    elif len(conns) == 1:
        name, entry, source = next(iter(conns.items()))
        entry, source = dict(entry), "active"
    elif single:
        entry, source = dict(single), "project"
    elif allow_missing or base:
        entry, source = {}, "none"
    else:
        names = ", ".join(sorted(conns)) or "none"
        raise ForgeError(
            "no saved SFTP connection for this project",
            f"saved connections: {names}. Run fivemforge server connect user@host --base /resources, or give user@host: fivemforge server push user@host --base /resources",
            next="fivemforge server connections",
        )
    if entry.get("address"):
        p = parse_address(entry.pop("address"))
        for k, v in p.items():
            if v and not entry.get(k):
                entry[k] = v
    h = str(entry.get("host") or "").strip()
    if not h and word:
        panel_guess = panel_mod.raw_fields(entry)
        for src in (single, profiles.get(word) or {}):
            got = panel_mod.raw_fields(src)
            for k in ("url", "server"):
                if got.get(k) and not panel_guess.get(k):
                    panel_guess[k] = got[k]
        if not (panel_guess.get("url") and panel_guess.get("server")):
            raise ForgeError("the connection has no host", "fivemforge server connect user@host --base /resources, or pass --panel <url> --panel-key-prompt for a panel-only connection")
    ssh = _ssh_values(h) if h else {}
    who = str(entry.get("user") or ssh.get("user") or (getpass.getuser() if h else ""))
    try:
        p_num = int(port if port is not None else (entry.get("port") or ssh.get("port") or 22))
    except (TypeError, ValueError) as e:
        raise ForgeError(f"port {port!r} is no number", "use the SSH port of the host, usually 22") from e
    b = str(base or entry.get("base") or "")
    if b:
        b = _clean_base(b)
    url = str(info or entry.get("info") or "")
    _check_info(url)
    panel_raw = panel_mod.raw_fields(entry)
    for src in (single, profiles.get(name) or {}, profiles.get(word) or {}):
        got = panel_mod.raw_fields(src)
        for k in ("url", "server", "key", "key_env", "full_hours"):
            if got.get(k) not in (None, "") and panel_raw.get(k) in (None, ""):
                panel_raw[k] = got[k]
    out = {
        "name": name,
        "source": source,
        "target": f"{who}@{h}" if h else "",
        "host": h,
        "hostname": str(entry.get("hostname") or h),
        "user": who,
        "port": p_num,
        "base": b,
        "info": url,
    }
    if panel_raw:
        out["panel"] = panel_raw
    return out


def remember(repo_dir, cfg: dict) -> str:
    """Keep an address that was used once so the next push or sync needs no address. Does not change an existing entry's base."""
    repo = Path(repo_dir).resolve()
    if not cfg.get("target") or not cfg.get("base"):
        return cfg.get("name", "")
    if cfg.get("name") and cfg.get("source") == "saved":
        return cfg["name"]
    try:
        data = read(repo)
        conns: dict = data["connections"]
        for n, e in conns.items():
            if e.get("host") == cfg.get("host") and e.get("user") == cfg.get("user") and int(e.get("port", 22)) == int(cfg.get("port", 22)):
                if not e.get("base"):
                    e["base"] = cfg["base"]
                write(repo, data)
                return n
        nm = _auto_name(str(cfg["host"]), str(cfg.get("user") or ""), conns, False)
        entry = {"host": cfg["host"], "user": cfg.get("user", ""), "port": int(cfg.get("port", 22)), "base": cfg["base"]}
        if cfg.get("hostname") and cfg["hostname"] != cfg["host"]:
            entry["hostname"] = cfg["hostname"]
        if cfg.get("info"):
            entry["info"] = cfg["info"]
        conns[nm] = entry
        if not data.get("active") or data["active"] not in conns:
            data["active"] = nm
        write(repo, data)
        return nm
    except (OSError, ForgeError):
        return cfg.get("name", "")


def resolve_for(repo_dir, word: str = "", *, base: str = "", info: str = "", port: int | None = None,
                allow_missing: bool = False, remember_used: bool = True) -> dict:
    out = resolve(repo_dir, word, base=base, info=info, port=port, allow_missing=allow_missing)
    if remember_used and out["source"] == "address" and out["target"] and out["base"]:
        saved = remember(repo_dir, out)
        if saved:
            out["name"] = saved
            out["saved"] = True
    return out
