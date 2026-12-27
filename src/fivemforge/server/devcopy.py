"""One-command local dev server clone (`server devcopy`) and safe deploy staging (`server deploy-plan`).

The source is only ever read. What is removed again is what an earlier run wrote: a clone carries the file MADE, a stage its DEPLOY.json.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import stat
import time
from pathlib import Path

from .. import leaks
from ..resources import find_resources, is_resource
from ..util import ForgeError, read_text, write_text
from . import cfg, changes, create, live, startup

MADE = ".forge-devcopy"
WROTE = ".forge-devcopy.json"  # {file: [size, time]} of what the last run wrote
ASIDE = ".forge-devcopy-aside"
_STREAM_EXTS = (".ydr", ".ydd", ".yft", ".ytd", ".ymap", ".ytyp", ".ybn", ".ycd", ".ymt", ".awc", ".rel", ".ypt")
_RECONNECT_EXTS = {".ymap", ".ytyp", ".ybn", ".ydd", ".ytd", ".ydr", ".yft", ".ymt"}
# What the clone sets itself, and what only makes sense on the real server.
OWN_LINES = {"sv_licensekey", "sv_hostname", "sv_maxclients", "sv_master1", "onesync", "mysql_connection_string", "steam_webapikey", "sv_endpointprivacy",
             "sv_projectname", "sv_projectdesc", "sv_listingiporverride", "sv_listinghostoverride", "sv_proxyiprange", "sv_forceindirectlisting"}


def _is_pure_stream(res) -> bool:
    m = res.manifest
    has_scripts = any(m.values(k) for k in ("shared_script", "server_script", "client_script"))
    return not has_scripts and any(f.lower().endswith(_STREAM_EXTS) for f in res.files)


def _link_dir(src: Path, dst: Path) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    if os.name == "nt":
        import _winapi  # `mklink` in cmd would read a path with & as two commands

        try:
            _winapi.CreateJunction(str(src), str(dst))
        except OSError as e:
            raise ForgeError(f"could not create junction {dst} -> {src}: {e}", "leave --link-streams out to copy the files") from e
    else:
        os.symlink(src, dst, target_is_directory=True)


def _files(folder: Path):
    """Every file below a folder, as paths relative to it; what lies behind a link belongs to somebody else."""
    for here, dirs, names in os.walk(folder):
        at = Path(here)
        dirs[:] = [d for d in dirs if not _is_link(at / d)]
        yield from ((at / n).relative_to(folder).as_posix() for n in names)


def _state(p: Path) -> list[int]:
    s = p.stat()
    return [s.st_size, s.st_mtime_ns]


class _Renewal:
    """What an earlier run wrote into this clone, so that a new run replaces that and nothing else.

    A file somebody changed or added since then stays where it is as long as nothing has to go there, else it is moved to `ASIDE`.
    """

    def __init__(self, out: Path):
        self.out = out
        try:
            self.old = json.loads(read_text(out / WROTE)) if (out / WROTE).is_file() else {}
        except ValueError:
            self.old = {}
        self.new: dict[str, list[int]] = {}
        self.aside: list[str] = []
        self.home = out / ASIDE / time.strftime("%Y%m%d-%H%M%S")

    def clear(self, name: str) -> None:
        """Make room for a file, folder or link of this name."""
        for up in reversed(Path(name).parents[:-1]):  # a file or a link where a folder has to be
            at = self.out / up
            if _is_link(at):
                _remove(at)
            elif at.is_file():
                self.clear(up.as_posix())
        p = self.out / name
        if _is_link(p):
            _remove(p)
        elif p.is_dir():
            for f in list(_files(p)):
                self.clear(f"{name}/{f}")
            _remove(p)
        elif p.exists():
            if self.old.get(name) == _state(p):
                _remove(p)
            else:
                (self.home / name).parent.mkdir(parents=True, exist_ok=True)
                shutil.move(p, self.home / name)
                self.aside.append(name)

    def copy(self, src: Path, name: str) -> None:
        dst = self.out / name
        if not dst.is_file() or _is_link(dst) or _state(dst) != _state(src):
            self.clear(name)
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)
        self.new[name] = _state(dst)

    def text(self, name: str, text: str) -> None:
        dst = self.out / name
        if not dst.is_file() or read_text(dst) != text:
            self.clear(name)
            write_text(dst, text)
        self.new[name] = _state(dst)

    def finish(self) -> None:
        """Take away what an earlier run wrote and the original no longer has; changed files stay."""
        for name in self.old.keys() - self.new.keys():
            p, ups = self.out / name, [self.out / up for up in Path(name).parents[:-1]]
            if any(map(_is_link, ups)) or not p.is_file() or _state(p) != self.old[name]:
                continue
            _remove(p)
            for up in ups:
                if any(up.iterdir()):
                    break
                up.rmdir()
        write_text(self.out / WROTE, json.dumps(self.new, separators=(",", ":")))


def _is_link(p: Path) -> bool:
    """A symlink or a junction; `is_symlink` does not know the second one."""
    try:
        return p.is_symlink() or bool(getattr(p.lstat(), "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT)
    except OSError:
        return False


def _remove(p: Path) -> None:
    """Take an earlier copy away. Of a link only the link goes, never what is behind it."""
    if _is_link(p):
        if p.is_symlink():
            p.unlink()
        else:
            os.rmdir(p)
    elif p.is_dir():
        for sub in list(p.iterdir()):
            _remove(sub)
        p.rmdir()
    elif p.exists():
        p.chmod(stat.S_IWRITE | stat.S_IREAD)
        p.unlink()


def _by_need(resources: list) -> list:
    """Dependencies first, else by name."""
    by = {r.name.lower(): r for r in resources}
    seen: set[str] = set()
    out: list = []

    def visit(r):
        if r.name.lower() in seen:
            return
        seen.add(r.name.lower())
        for d in startup.declared(r):
            if d.lower() in by:
                visit(by[d.lower()])
        out.append(r)

    for r in sorted(resources, key=lambda x: x.name.lower()):
        visit(r)
    return out


def _quoted(x: str) -> str:
    return x if re.fullmatch(r"[\w.:@/+-]+", x) else '"' + x.replace("\\", "\\\\").replace('"', '\\"') + '"'


def _settings_of(server: Path, found: list) -> tuple[list[str], list[str]]:
    """(lines a clone may have, names of those left out): rights, convars and the game build; no secrets, no rights of real people."""
    keep, out = [], []
    for x in cfg.parse(server, resources={r.name: r for r in found}).lines:
        name = x.name.lower()
        if x.convar:
            key, value = x.convar
            if key.lower() in OWN_LINES:
                continue
            line = f"set {key} {value}"
            if cfg.is_secret(key, value) or leaks.mask(line) != line or leaks.PERSON.search(value):
                out.append(key)
                continue
            keep.append(" ".join([x.name if x.name in cfg.SETTERS else "set", key, _quoted(value)]))
        elif name in startup.RIGHTS:
            if any(live.NAME in a for a in x.args):
                continue
            if any(a.lower().startswith("identifier.") for a in x.args):
                out.append(f"{name} for a person")
                continue
            keep.append(" ".join([name, *map(_quoted, x.args)]))
    return keep, list(dict.fromkeys(out))


def _posts_to_discord(res) -> bool:
    for f in res.files:
        if f.lower().endswith((".lua", ".js", ".json", ".cfg")):
            p = res.path / f
            try:
                if p.stat().st_size < 1_000_000 and leaks.WEBHOOK.search(read_text(p)):
                    return True
            except OSError:
                continue
    return False


def _sources(src: Path, out: Path) -> tuple[Path, Path | None]:
    """(folder of the resources, server folder), after a look at where the copy would go."""
    if not src.is_dir():
        raise ForgeError(f"no source folder {src}", "pass a server folder or resources folder")
    root = src / "resources" if (src / "resources").is_dir() and not is_resource(src) else src
    server = startup.server_of(src)
    for there in {src, root, server or src}:
        if there == out or there in out.parents or out in there.parents:
            raise ForgeError("source and copy lie in each other", f"pick a folder outside {there}; --force does not change that")
    if out.is_file():
        raise ForgeError(f"{out} is a file", "--out takes a folder")
    return root, server


def devcopy(src, out, *, link_streams: bool = False, keep_encrypted: bool = False, port: int = 30120, force: bool = False) -> dict:
    """Create a loopback development clone of a server/resources folder with forge-live installed."""
    src_p, out_p = Path(src).resolve(), Path(out).resolve()
    res_root, server = _sources(src_p, out_p)
    if out_p.exists() and any(out_p.iterdir()):
        if not force:
            raise ForgeError(f"{out_p} is not empty", "pick a new folder, or pass --force to renew a copy the forge made")
        if not (out_p / MADE).is_file():
            raise ForgeError(f"{out_p} was not made by server devcopy", "--force only renews such a copy; pick a new folder")
    ignored = {str(x).strip("/").lower() for x in changes.profile(server or src_p).get("ignore_dirs") or ()}
    found = [r for r in find_resources(res_root) if r.name != live.NAME and not ignored & {x.lower() for x in r.path.relative_to(res_root).parts}]
    if not found:
        raise ForgeError(f"no resources found under {res_root}", "pass a folder containing FiveM resources")
    if server:  # its order, and only what it starts
        started = [r.name for r in startup.read(server, found).order]
        lines, left_out = _settings_of(server, found)
    else:
        started, lines, left_out = [r.name for r in _by_need(found)], [], []

    write_text(out_p / MADE, "Made by fivemforge server devcopy; --force makes it again.\n")
    renew = _Renewal(out_p)
    copied, linked, skipped, sql_files, webhooks, no_modules = [], [], [], [], [], []
    for res in found:
        dst = out_p / "resources" / res.path.relative_to(res_root)
        name = dst.relative_to(out_p).as_posix()
        if (res.path / ".fxap").is_file() and not keep_encrypted:
            skipped.append(res.name)
            continue
        if link_streams and _is_pure_stream(res):
            renew.clear(name)
            _link_dir(res.path, dst)
            linked.append(res.name)
        else:
            if _is_link(dst):
                _remove(dst)
            for f in _files(res.path):
                if not {".git", "node_modules"} & set(f.split("/")):
                    renew.copy(res.path / f, f"{name}/{f}")
            copied.append(res.name)
            if (res.path / "node_modules").is_dir():
                no_modules.append(res.name)
            if _posts_to_discord(res):
                webhooks.append(res.name)
        sql_files += [f"{res.name}/{f}" for f in res.files if f.lower().endswith(".sql")]

    there, by = {*copied, *linked}, {r.name: r for r in found}
    broken: dict[str, str] = {}
    for name in started:  # in start order, so what a missing resource takes with it is known by then
        lost = next((d for d in startup.declared(by[name]) if d in skipped or d in broken), None)
        if name in there and lost:
            broken[name] = lost
    order = [n for n in started if n in there]
    title = re.sub(r'["\\]', "", (server or src_p).name)
    text = [
        "# Local loopback development server created by FiveM-Forge",
        "exec secrets.cfg",
        f'endpoint_add_tcp "127.0.0.1:{int(port)}"',
        f'endpoint_add_udp "127.0.0.1:{int(port)}"',
        "sv_maxClients 8",
        'sv_master1 ""',
        "onesync on",
        f'sv_hostname "{title} (local dev)"',
        "",
        *(["# settings of the original, without its secrets", *lines, ""] if lines else []),
        *(f"ensure {_quoted(n)}" for n in order),
    ]
    renew.text("server.cfg", "\n".join(text) + "\n")
    if not (out_p / "secrets.cfg").exists():
        write_text(
            out_p / "secrets.cfg",
            "# Type your own FiveM license key from https://portal.cfx.re/servers/registration-keys\n"
            'set sv_licenseKey ""\n'
            'set mysql_connection_string "mysql://root@127.0.0.1/fivem_dev?charset=utf8mb4"\n',
        )
    if not (out_p / ".gitignore").exists():
        write_text(out_p / ".gitignore", create.GITIGNORE)
    live_info = live.install(out_p)
    renew.new["server.cfg"] = _state(out_p / "server.cfg")  # with the line of forge-live
    renew.finish()

    warn = []
    if webhooks:
        warn.append("these resources hold Discord webhooks and would post to the real channels: " + ", ".join(webhooks[:12]))
    if no_modules:
        warn.append("node_modules was not copied, `yarn` builds it again when the server starts: " + ", ".join(no_modules[:12]))
    if broken:
        warn.append("will not start, a resource they need is encrypted and was left out: " + ", ".join(f"{k} ({v})" for k, v in list(broken.items())[:12]))
    if left_out:
        warn.append("settings left out because they hold secrets or persons: " + ", ".join(left_out[:12]))
    if renew.aside:
        warn.append(f"files changed or added in the copy had to make room and lie in {renew.home}: " + ", ".join(renew.aside[:12]))
    if server is None:
        warn.append("no server.cfg beside the resources: every resource is started, dependencies first")
    idle = [r.name for r in found if r.name in there and r.name not in started]
    return {
        "ok": True,
        "server": str(out_p),
        "copied": len(copied),
        "linked_streams": len(linked),
        "started": len(order),
        **({"not_started_like_the_original": idle[:20]} if idle else {}),
        "skipped_encrypted": skipped[:40],
        "sql_files": sql_files[:20],
        **({"warnings": warn} if warn else {}),
        "forge_live": live_info["installed"],
        "next": f'put your license key into "{out_p / "secrets.cfg"}", then: fivemforge server start "{out_p}"',
    }


def deploy_plan(repo_dir, *, since: str = "HEAD~1", out=None, full: bool = False, force: bool = False,
                base: str = "/resources", bridge_path: str | None = None) -> dict:
    """Changed files since a git ref by resource, without the server's own files; --out puts the safe ones into a folder."""
    from ..util import shell_word
    from .mailbox import DEFAULT_NAME, compact, live_rules

    repo = Path(repo_dir).resolve()
    ch = changes.read(repo, since)
    rules = live_rules(ch, bridge=(bridge_path or "").rstrip("/").rsplit("/", 1)[-1] or DEFAULT_NAME)
    touched = rules["targets"]
    full_restart = bool(rules["whole"] or rules["protected"])
    co_deps = rules["deps"]
    blockers = list(rules["blockers"])
    if since == "working":
        blockers.append("commit the changes before uploading")
    if not ch.files and not ch.deleted:
        blockers.append("no deployable resource files in this comparison")
    live_ok = not blockers
    folder = shell_word(repo_dir)
    ref = shell_word(since)
    args = f"--server {folder} --since {ref} --base {shell_word(base)} --dry-run"
    if live_ok:
        next_cmd = "fivemforge server mailbox push " + args + (f" --bridge {shell_word(bridge_path)}" if bridge_path else "")
        recommended = next_cmd + ("  (when 0 players are online)" if rules["empty"] else "")
    elif not ch.files and not ch.deleted or since == "working" or ch.deleted or rules["odd"]:
        next_cmd = f"git -C {folder} status --short"
        recommended = "; ".join(blockers)
    else:
        next_cmd = "fivemforge server push " + args
        recommended = next_cmd + "  (server stopped)"
    alive = {r.name for r in find_resources(repo / ch.root)} if ch.deleted else set(touched)
    facts = {
        "resources": touched,
        "full_restart_required": full_restart,
        "reconnect_required": any(Path(f).suffix.lower() in _RECONNECT_EXTS for f in (*ch.files, *ch.deleted)),
        "restart_commands": ["full server restart"] if full_restart else [f"ensure {r}" if r in alive else f"stop {r}" for r in touched],
        "live_push_ok": live_ok,
        "needs_refresh": rules["refresh"],
        "needs_empty_server": rules["empty"],
        "recommended": recommended,
        **({"from_commit": ch.base_commit, "to_commit": ch.head_commit} if ch.head_commit else {}),
        **({"live_push_blockers": blockers} if blockers else {}),
        **({"co_dependents": co_deps} if co_deps else {}),
        **({"spaced_resources": rules["spaced"]} if rules["spaced"] else {}),
    }
    result: dict = {"ok": True, "since": since, "changed_total": ch.total, **ch.listed(full), **facts, "next": next_cmd}
    if ch.deleted:
        result["note"] = "delete the files under `deleted` on the server by hand"
    if out:
        out_p = Path(out).resolve()
        if out_p == repo or out_p in repo.parents:
            raise ForgeError("--out must not hold the repository", "use an empty folder")
        _empty_stage(out_p, force)
        content = {} if since == "working" else changes.blobs(repo, ch.head_commit, ch.files)
        for rel in ch.files:
            dst = out_p / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            if rel in content:
                dst.write_bytes(content[rel])
            else:
                shutil.copy2(repo / rel, dst)
        write_text(out_p / "DEPLOY.json", json.dumps({"since": since, **ch.listed(True), **facts}, indent=2) + "\n")
        result["staged_to"] = str(out_p)
        result["manifest"] = str(out_p / "DEPLOY.json")
    return compact(result, full)


def _empty_stage(out: Path, force: bool) -> None:
    """Files of an earlier plan would be uploaded with the new ones. Only what that plan wrote is removed."""
    if not out.exists():
        return
    if not out.is_dir():
        raise ForgeError(f"{out} is a file", "--out takes a folder")
    try:
        plan = json.loads(read_text(out / "DEPLOY.json"))
        old = [x for x in plan["safe_files"] if isinstance(x, str)] + ["DEPLOY.json"]
    except (OSError, ValueError, KeyError, TypeError):
        old = []
    for rel in old:
        p = (out / rel).resolve()
        if out in p.parents and p.is_file():
            p.unlink()
            for d in p.parents:
                if d == out or any(d.iterdir()):
                    break
                d.rmdir()
    if any(out.iterdir()) and not force:
        raise ForgeError(f"{out} holds files that no plan put there", "use an empty folder, or --force to add to it")
