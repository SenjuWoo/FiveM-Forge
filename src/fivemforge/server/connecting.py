"""`host connect`: one saved server from an address, a shared block of the project, or the page of a panel.

What is not said comes from the shared `sftp` block of .fivemforge.json, from ~/.ssh/config, then from this PC's account. Passwords are never
asked for: sftp itself does that when it signs in. The key of a panel is saved in .fivemforge/, which git ignores, and never printed.
"""
from __future__ import annotations

import getpass
import re
from pathlib import Path

from ..util import ForgeError
from . import connections, quote
from . import panel as panels
from .serverfiles import _hours

SHARED = ("base", "info", "note", "panel", "panel_server", "panel_key", "panel_key_env", "panel_full_hours")


def connect(repo_dir, target: str = "", *, user: str = "", host: str = "", port: int | None = None, base: str = "", info: str = "", name: str = "",
            default: bool = False, note: str = "", **panel_options) -> dict:
    repo = Path(repo_dir).resolve()
    data = connections.read(repo)
    chosen, given, origin = _start_from(repo, target, host, name, bool(panel_options.get("panel") or panel_options.get("panel_server")))
    chosen.update({k: v for k, v in (("user", user), ("port", port), ("base", base), ("info", info), ("note", note)) if v})
    raw = _panel(chosen, **panel_options)
    entry, notes = _entry(chosen, raw)
    known: dict = data["connections"]
    saved_as = (name or given).strip() or _name_for(known, entry)
    known[saved_as] = entry
    if default or data.get("active") not in known:
        data["active"] = saved_as
    path = connections.write(repo, data)
    out = {"ok": True, "connection": saved_as, "active": data["active"], "target": f"{entry['user']}@{entry['host']}" if entry.get("host") else "",
           "host": entry.get("host", ""), "user": entry.get("user", ""), "port": entry.get("port", 22), "base": entry["base"], "saved": str(path),
           **{k: entry[k] for k in ("hostname", "info", "note") if entry.get(k)}, **({"from": ".fivemforge.json sftp"} if origin == "project" else {})}
    if raw.get("url"):
        shown, more = _panel_answer(entry)
        out.update(shown)
        notes += more
    out["notes"] = [*notes, "the login lies in .fivemforge/, which git ignores: every person connects with an account of his own"]
    return {**out, **_first_steps(repo, saved_as, out)}


def _start_from(repo: Path, target: str, host: str, name: str, only_panel: bool) -> tuple[dict, str, str]:
    """(values, name, where they come from): an address, a named block of the project, its only block, or nothing but a panel."""
    single, profiles = connections._shared(repo)
    single = _with_address(dict(single))
    if host or target and target not in profiles:
        shared = {k: single[k] for k in SHARED if single.get(k)}
        return {**shared, **{k: v for k, v in connections.parse_address(host or target).items() if v}}, "", "address"
    word = target or (name if name in profiles else "") or (next(iter(profiles)) if len(profiles) == 1 and not single else "")
    if word:
        return _with_address(dict(profiles[word])), word, "project"
    if single:
        return single, "", "project"
    if only_panel:
        return {}, "", "panel"
    raise ForgeError("which server? Give its SFTP address, as the panel of your host shows it", "a panel key is enough to look at the server, without an upload: "
                     "--panel https://<panel>/server/<id> --panel-key-prompt", next="fivemforge host connect user@host --base /resources")


def _with_address(block: dict) -> dict:
    if block.get("address"):
        for k, v in connections.parse_address(block.pop("address")).items():
            if v and not block.get(k):
                block[k] = v
    return block


def _panel(chosen: dict, *, panel: str = "", panel_server: str = "", panel_key: str = "", panel_key_env: str = "", panel_key_prompt: bool = False,
           panel_full_hours: float | None = None) -> dict:
    """The panel part: address and short id belong together, and a key needs both."""
    raw = panels.raw_fields(chosen)
    if panel or raw.get("url") and (panel_server or not raw.get("server")):
        found = panels.parse_panel(panel or str(raw["url"]), panel_server or str(raw.get("server") or ""))
        raw["url"] = found["url"]
        raw["server"] = found["server"] or raw.get("server", "")
    elif panel_server:
        raw["server"] = panel_server
    if panel_key_prompt and not panel_key:
        panel_key = getpass.getpass("Panel Client API key (hidden): ").strip()
    raw.update({k: v for k, v in (("key", panel_key), ("key_env", panel_key_env)) if v})
    if panel_full_hours is not None:
        raw["full_hours"] = _hours(panel_full_hours)
    if not any(raw.get(k) for k in ("url", "server", "key", "key_env")):
        return {}
    if not raw.get("url"):
        raise ForgeError("the panel needs its address", "pass --panel with the page of the server: https://control.example/server/<id>")
    if not raw.get("server"):
        raise ForgeError(f"the panel address {raw['url']!r} has no server short id", "open the server in the panel and copy that address, .../server/<id>, or add --panel-server <id>")
    return raw


def _entry(chosen: dict, raw: dict) -> tuple[dict, list[str]]:
    host, notes = str(chosen.get("host") or "").strip(), []
    if not host and not raw:
        raise ForgeError("the connection has no host", "fivemforge host connect user@host --base /resources")
    entry: dict = {"base": connections._clean_base(str(chosen.get("base") or "/resources"))}
    if not chosen.get("base"):
        notes.append("base /resources was assumed; pass --base when the SFTP login shows the folder elsewhere")
    if host:
        ssh = connections._ssh_values(host)
        user = str(chosen.get("user") or ssh.get("user") or getpass.getuser())
        if not (chosen.get("user") or ssh.get("user")):
            notes.append(f"user {user!r} came from this PC's account; pass --user to change it")
        entry.update(host=host, user=user, port=_port(chosen.get("port") or ssh.get("port") or 22))
        if ssh.get("hostname") and ssh["hostname"] != host:
            entry["hostname"] = ssh["hostname"]
    if chosen.get("info"):
        connections._check_info(str(chosen["info"]))
        entry["info"] = str(chosen["info"])
    if chosen.get("note"):
        entry["note"] = str(chosen["note"])
    for field, key in (("panel", "url"), ("panel_server", "server"), ("panel_key", "key"), ("panel_key_env", "key_env")):
        if raw.get(key):
            entry[field] = str(raw[key])
    if raw.get("full_hours") not in (None, ""):
        entry["panel_full_hours"] = float(raw["full_hours"])
    return entry, notes


def _port(value) -> int:
    try:
        port = int(value)
    except (TypeError, ValueError) as e:
        raise ForgeError(f"port {value!r} is no number", "use the SFTP port the host shows, usually 22 or 2022") from e
    if not 1 <= port <= 65535:
        raise ForgeError(f"port {port} is out of range", "use 1 to 65535, usually 22")
    return port


def _name_for(known: dict, entry: dict) -> str:
    """The name this server has already, else one made from its address."""
    if entry.get("host"):
        same = next((n for n, e in known.items() if all(e.get(k) == entry[k] for k in ("host", "user")) and int(e.get("port", 22)) == entry["port"]), "")
        return same or connections._auto_name(entry["host"], entry["user"], known, False)
    stem = "panel-" + (re.sub(r"[^A-Za-z0-9._-]+", "-", entry["panel_server"]).strip("-.") or "server")
    name, n = stem, 1
    while name in known and (known[name].get("panel"), known[name].get("panel_server")) != (entry["panel"], entry["panel_server"]):
        n += 1
        name = f"{stem}-{n}"
    return name


def _panel_answer(entry: dict) -> tuple[dict, list[str]]:
    out = {"panel": entry["panel"], "panel_server": entry["panel_server"], "panel_key_saved": bool(entry.get("panel_key")),
           **{k: entry[k] for k in ("panel_key_env", "panel_full_hours") if entry.get(k) is not None}}
    cfg = panels.settings({"panel": {"url": entry["panel"], "server": entry["panel_server"], "key": entry.get("panel_key", ""), "key_env": entry.get("panel_key_env", ""),
                                    "full_hours": entry.get("panel_full_hours", panels.DEFAULT_FULL_HOURS)}})
    got = panels.check(cfg)
    ready, why = bool(got.get("full_scan")), got.get("full_scan_reason") or ""
    out["panel_check"] = {k: v for k, v in got.items() if k != "setup"}
    out["panel_full_scan"] = {"ready": ready, "method": got.get("full_scan_method") or "files/list+files/download", **({"reason": why} if why else {})}
    if got.get("setup") and not (got.get("ok") and ready):
        out["panel_setup"] = got["setup"]
    if not cfg.get("key"):
        note = "no panel key yet: connect again with --panel-key-prompt, or set FIVEMFORGE_PANEL_KEY; until then `host sync` reads every file"
    elif not got.get("ok"):
        note = f"the panel did not answer as it should ({got.get('reason')}); `host sync --all --no-activity` reads every file over SFTP meanwhile"
    elif not ready:
        note = f"the key may read the log but not the files ({why}); reading them needs an SFTP target"
    elif not entry.get("host"):
        note = "panel-only connection: `host sync` works, an upload needs an SFTP target, too"
    else:
        note = "`host sync --all` asks the log of the panel first and reads only what was written since the last time"
    return out, [note]


def _first_steps(repo: Path, name: str, out: dict) -> dict:
    from . import awareness, hosted

    at = hosted.Place(repo, out["base"], connections.resolve(repo, name))
    ready = awareness.prerequisites(at, "", listed=bool((out.get("panel_full_scan") or {}).get("ready", True)))
    here = "" if repo == Path.cwd().resolve() else f" --server {quote(repo)}"
    steps = {}
    if not ready["git_repo"] or not ready["commit"]:
        steps["migration"] = ["once, in the project folder: git init && git add -A && git commit -m \"What lies on the server\"",
                              "then compare it with the server: fivemforge host sync --all --apply", "that sets the tag `live`, and from then on `host push` knows what changed"]
    elif not ready["baseline_ref"]:
        steps["migration"] = ["compare the project with the server once: fivemforge host sync --all --apply; that sets the tag `live`"]
    after = "push --dry-run" if ready["baseline_ref"] and out["host"] else "sync --all"
    return {"prerequisites": ready, **steps, "next": f"fivemforge host {after}{here}"}
