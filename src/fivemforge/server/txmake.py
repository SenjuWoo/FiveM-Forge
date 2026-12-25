"""Write a recipe of txAdmin from a server folder, or from a framework.

Code of others is downloaded where it comes from, at the commit or release the forge has pinned and compared; it is not copied into
the recipe. A resource of the server's own needs a repository of its owner. The cfg files stand in the recipe itself, without what
belongs to one machine: key, logins, addresses, admins and settings for development.
"""

from __future__ import annotations

import re
import tempfile
from pathlib import Path

from .. import leaks
from ..resources import find_resources
from ..util import ForgeError, read_text, run_proc, which, write_text
from . import cfg, create, quote, settings, txrecipe, txrun

LOCAL_ONLY = {"qb-devlogin", "forge-live"}  # what the forge adds for development
PLACED = {  # a setting of one machine -> the line txAdmin fills in, or nothing
    "sv_licensekey": 'sv_licenseKey "{{svLicense}}"',
    "mysql_connection_string": 'set mysql_connection_string "{{dbConnectionString}}"',
    "sv_maxclients": "sv_maxClients {{maxClients}}",
    "sv_hostname": 'sv_hostname "{{serverName}}"',
    "sv_projectname": 'sets sv_projectName "{{serverName}}"',
    "onesync": "",  # txAdmin sets it from $onesync and comments the line out
    **dict.fromkeys(
        (
            "sv_devmode",
            "sv_registermulticastdns",
            "sv_endpoints",
            "sv_proxyipranges",
            "sv_forceindirectlisting",
            "sv_listinghostoverride",
            "sv_listingipoverride",
            "steam_webapikey",
        ),
        "",
    ),
}
PRIVATE = re.compile(r"secret|token|password|webhook|api_?key", re.I)  # convars that hold one, whatever it looks like
CARRY = 60_000  # bytes of one changed file that still belong into a recipe


def _tree(folder: Path) -> dict[str, Path]:
    """Every file that a server gets from there."""
    return {rel.as_posix(): p for p in folder.rglob("*") if p.is_file() and not create.IGNORE("", (rel := p.relative_to(folder)).parts)}


def _same(a: Path, b: Path) -> bool:
    return a.stat().st_size == b.stat().st_size and a.read_bytes() == b.read_bytes()


def _origin(res, index: dict[str, list[tuple[txrun.Source, Path]]]) -> tuple[txrun.Source, str, dict[str, Path]] | None:
    """(source, path inside of it, {changed file: path}) of a resource that is a copy of a pinned one."""
    mine, best = _tree(res.path), None
    for x, there in index.get(res.name, ()):
        theirs = _tree(there)
        changed = {k: p for k, p in mine.items() if k not in theirs or not _same(p, theirs[k])}
        if set(theirs) <= set(mine) and len(changed) * 2 < len(mine) and (best is None or len(changed) < len(best[2])):
            best = (x, there.relative_to(x.root).as_posix(), changed)
    return best


def _git_home(server: Path) -> str | None:
    """owner/name@commit when the server folder is a clone of a GitHub repository."""
    if not which("git"):
        return None
    url = run_proc(["git", "-C", server, "remote", "get-url", "origin"], timeout=20)["stdout"].strip()
    m = re.search(r"github\.com[/:]([\w.-]+)/([\w.-]+?)(\.git)?$", url)
    head = run_proc(["git", "-C", server, "rev-parse", "HEAD"], timeout=20)["stdout"].strip()
    top = run_proc(["git", "-C", server, "rev-parse", "--show-toplevel"], timeout=20)["stdout"].strip()
    return f"{m[1]}/{m[2]}@{head}" if m and head and top and Path(top).resolve() == server else None


# ---- server.cfg --------------------------------------------------------------------------------------------------------------------


def _config(server: Path, name: str, dropped: set[str], uses_db: bool, notes: list[str]) -> str:
    """One cfg file with everything of this machine taken out. `notes` collects what a person should know."""
    text = read_text(server / name)
    by_line: dict[int, list[cfg.Line]] = {}
    for no, part, hidden in cfg.commands(text):
        if args := cfg.tokenize(part):
            by_line.setdefault(no, []).append(cfg.Line(name, no, args[0], args[1:]))
    out, seen = [], set()
    for no, row in enumerate(text.split("\n"), 1):
        here = by_line.get(no, [])
        if not here:
            out.append(leaks.mask(row))
            continue
        kept = row
        for x in here:
            key = (x.convar[0] if x.convar else x.name).lower()
            instead = row
            if key in PLACED:
                instead = PLACED[key] if uses_db or key != "mysql_connection_string" else ""
            elif x.name in ("endpoint_add_tcp", "endpoint_add_udp"):
                key, instead = "endpoints", "{{serverEndpoints}}"
            elif x.name in ("ensure", "start") and x.args and x.args[0] in dropped:
                instead = ""
            elif x.name == "exec" and x.args and x.args[0] == "secrets.cfg":
                instead = 'sv_licenseKey "{{svLicense}}"' + ('\nset mysql_connection_string "{{dbConnectionString}}"' if uses_db else "")
                seen |= {"sv_licensekey", "mysql_connection_string"}
            elif x.name in ("add_principal", "remove_principal") and x.args and x.args[0].startswith("identifier."):
                instead = ""
                notes.append(f"{name}:{no}: an admin of this server was left out; txAdmin adds the one who runs the recipe")
            elif key == "sv_master1" and not x.convar[1]:
                instead = ""
            elif x.convar and x.convar[1] and (PRIVATE.search(key) or next(leaks.find(row), None)):
                instead = f'{x.name if x.name in cfg.SETTERS else "set"} {x.convar[0]} ""'
                notes.append(f"{name}:{no}: {x.convar[0]} held a secret and is empty now")
            if instead != row:
                if len(here) > 1:
                    raise ForgeError(f"{name}:{no} holds several commands, one of them for this machine only", "one command on each line")
                kept = "" if key in seen and key in (*PLACED, "endpoints") else instead
                if key in PLACED or key == "endpoints":
                    seen.add(key)
        if kept or not row.strip():
            out.append(kept)
    return "\n".join(out)


def _tidy(text: str) -> str:
    """Without remarks that talk about what is gone, and without rows of empty lines."""
    text = re.sub(
        r"(?m)^# (---- Network: this PC only|For players from outside|An empty value keeps|at https://portal|"
        r"OneSync is on by default|Git ignores this file|sv_devMode gives).*\n",
        "",
        text,
    )
    return re.sub(r"\n{3,}", "\n\n", text).strip("\n") + "\n"


# ---- the recipe ----------------------------------------------------------------------------------------------------------------------


def make(source: str, out: Path, repo: str | None = None, name: str | None = None, edition: str = "legacy", force: bool = False) -> dict:
    out = Path(out).resolve()
    if out.suffix.lower() not in (".yaml", ".yml"):
        raise ForgeError(f"{out.name} is no name for a recipe", "--out <name>.yaml")
    if out.exists() and not force:
        raise ForgeError(f"{out} exists", "another name, or --force")
    if source in create.LAYOUT and not Path(source).exists():
        with tempfile.TemporaryDirectory(prefix="forge-recipe-", ignore_cleanup_errors=True) as td:
            create.create(Path(td) / "server", source, edition, name or "FiveM server")
            return _write(Path(td).resolve() / "server", out, repo, name or f"{create.TITLE[source].split(' with ')[0]} base", source)
    server = Path(source).resolve()
    if not (server / "server.cfg").is_file():
        raise ForgeError(
            f"{source} is neither a server folder nor a framework",
            "a folder with server.cfg, or one of " + ", ".join(create.LAYOUT),
            next="fivemforge txrecipe make qbox --out recipe.yaml",
        )
    return _write(server, out, repo, name, None)


class _Sources:
    """The pinned sources a recipe downloads, each once."""

    def __init__(self):
        self.all, self.tasks, self.places = txrun.sources(), [], {}
        self.index: dict[str, list[tuple[txrun.Source, Path]]] = {}
        for x in self.all:
            for m in (m for f in x.folders() for m in f.rglob("*") if m.name in ("fxmanifest.lua", "__resource.lua")):
                self.index.setdefault(m.parent.name, []).append((x, m.parent))
        self._files: dict[int, list[tuple[txrun.Source, Path]]] = {}

    def place(self, x: txrun.Source, inner: str) -> str:
        """Where the recipe finds this path of a source; the first call adds the download."""
        if x not in self.places:
            here = self.places[x] = f"./tmp/{len(self.places) + 1}"
            if x.pin[0] == "zip":
                m = txrun.RELEASE.match(x.pin[1])
                self.tasks += [
                    {"#": f"{x.repo} {m[2]}", "action": "download_file", "url": x.pin[1], "path": f"./tmp/{m[3]}"},
                    {"action": "unzip", "src": f"./tmp/{m[3]}", "dest": here},
                ]
            else:
                sub = {"subpath": x.pin[3]} if len(x.pin) > 3 else {}
                self.tasks.append(
                    {"#": x.repo, "action": "download_github", "src": f"https://github.com/{x.repo}", "ref": x.pin[2], **sub, "dest": here}
                )
        return self.places[x] + ("" if inner == "." else f"/{inner}")

    def twin(self, p: Path) -> str | None:
        """Where the recipe finds a file with the same content under another name."""
        if not self._files:
            for x in self.all:
                for q in _tree(x.root).values() if x.pin[0] == "git" else ():
                    self._files.setdefault(q.stat().st_size, []).append((x, q))
        for x, q in self._files.get(p.stat().st_size, ()):
            if q.read_bytes() == p.read_bytes():
                return self.place(x, q.relative_to(x.root).as_posix())
        return None


def _resources(server: Path, out: Path, repo: str | None) -> tuple[list[dict], list[str], int]:
    """(tasks, names of the server's own resources, how many resources)"""
    sources, copies, own, changed = _Sources(), [], [], []
    found = [r for r in find_resources(server / "resources") if r.name not in LOCAL_ONLY]
    for res in found:
        dest = "./" + res.path.relative_to(server).as_posix()
        origin = _origin(res, sources.index)
        if not origin:
            own.append(res)
            copies.append({"action": "copy_path", "src": "./tmp/own" + dest[1:], "dest": dest})
            continue
        source, inner, other = origin
        copies.append({"action": "copy_path", "src": sources.place(source, inner), "dest": dest})
        changed += [(p, f"{dest}/{rel}") for rel, p in sorted(other.items())]

    for p, dest in changed:
        if src := sources.twin(p):
            copies.append({"action": "copy_path", "src": src, "dest": dest, "overwrite": True})
            continue
        try:
            text = p.read_bytes().decode("utf-8")
        except UnicodeDecodeError:
            text = ""
        if not text or len(text) > CARRY:
            raise ForgeError(
                f"{dest[2:]} differs from its source and does not fit into a recipe", "put that resource into your repository under another name"
            )
        copies.append({"#": f"changed in this server: {p.name}", "action": "write_file", "file": dest, "data": text})

    if own:
        m = re.fullmatch(r"([\w.-]+/[\w.-]+)@([0-9a-f]{40})", repo or "")
        if not m:
            names = ", ".join(r.name for r in own[:12]) + (f" and {len(own) - 12} more" if len(own) > 12 else "")
            raise ForgeError(
                f"--repo {repo} names no commit" if repo else f"a recipe cannot download these yet: {names}",
                "push the server folder without secrets.cfg to a public repository on GitHub, and name it with --repo <owner/name>@<commit>, "
                "the 40 characters of `git rev-parse HEAD`",
                next=f"fivemforge txrecipe make {quote(server)} --out {quote(out)} --repo {_git_home(server) or '<owner/name>@<commit>'}",
            )
        sources.tasks.append(
            {"#": "the resources of this server", "action": "download_github", "src": f"https://github.com/{m[1]}", "ref": m[2], "dest": "./tmp/own"}
        )
    if copies:
        copies[0] = {"#": "every resource to its place", **copies[0]}
    empty = [p.name for p in (server / "resources").glob("[[]*[]]") if p.is_dir() and not any(r.path.is_relative_to(p) for r in found)]
    dirs = [{"action": "ensure_dir", "path": f"./resources/{n}"} for n in empty] or (
        [] if found else [{"action": "ensure_dir", "path": "./resources"}]
    )
    return sources.tasks + copies + dirs, [r.name for r in own], len(found)


def _tables(server: Path) -> list[dict]:
    tasks = [
        {
            "#": "txAdmin makes the database with the old utf8; tables without a character set of their own take utf8mb4 from here on",
            "action": "connect_database",
        },
        {"action": "query_database", "query": "ALTER DATABASE CHARACTER SET utf8mb4 COLLATE utf8mb4_general_ci"},
    ]
    for p in sorted((server / "sql").glob("*.sql")):
        tasks += [
            {"action": "write_file", "file": f"./tmp/sql/{p.name}", "data": read_text(p).replace("\r\n", "\n")},
            {"action": "query_database", "file": f"./tmp/sql/{p.name}"},
        ]
    return tasks


def _write(server: Path, out: Path, repo: str | None, name: str | None, framework: str | None) -> dict:
    whole, notes = cfg.parse(server), []
    tasks, own, count = _resources(server, out, repo)
    uses_db = bool(whole.get("mysql_connection_string")) or any((server / "sql").glob("*.sql"))
    if uses_db:
        tables = _tables(server)
        tasks += tables
        if len(tables) == 2:
            notes.append("the server uses a database, and there is no sql/ folder with its tables; add query_database steps for them")
    for n in [*[n for n in whole.files if n not in ("server.cfg", "secrets.cfg")], "server.cfg"]:
        text = _tidy(_config(server, n, LOCAL_ONLY, uses_db, notes))
        if n == "server.cfg":
            text = ("" if "{{serverEndpoints}}" in text else "{{serverEndpoints}}\n") + text
            text += ("" if "{{svLicense}}" in text else '\nsv_licenseKey "{{svLicense}}"\n') + "\n# whoever ran the recipe\n{{addPrincipalsMaster}}\n"
        tasks.append({"action": "write_file", "file": f"./{n}", "data": text})
    tasks[-1] = {"#": "the settings; txAdmin fills in {{...}}", **tasks[-1]}
    tasks.append({"action": "remove_path", "path": "./tmp"})
    for x in whole.lines:
        if x.file == "secrets.cfg" and x.convar and x.convar[0].lower() not in PLACED:
            notes.append(f"secrets.cfg also sets {x.convar[0]}; a person adds it on the new server")

    manifests = [r.manifest for r in find_resources(server / "resources")]
    need = [int(x) for m in manifests for d in m.values("dependency") + m.values("dependencie") for x in re.findall(r"/server:(\d+)", d)]
    title = framework or settings(server).get("framework") or "none"
    text = txrecipe.dump(
        {
            "$engine": 3,
            **({"$minFxVersion": max(need)} if need else {}),
            **({} if settings(server)["edition"] == "enhanced" else {"$onesync": "legacy" if whole.value("onesync") == "legacy" else "on"}),
            "name": (name or whole.value("sv_projectName") or whole.value("sv_hostname") or server.name)[:40],
            "version": "1.0.0",
            "author": repo.split("/")[0] if repo else "unknown",
            "description": f"{create.TITLE.get(title, title)}, {count} resources",
        },
        tasks,
    )
    data = txrecipe.load(text)
    findings = txrecipe.check(txrecipe.Recipe(text, data, data["tasks"]))
    if secret := next((f for f in findings if f["rule"] == "TX-SECRET"), None):
        raise ForgeError(f"the recipe would hold {secret['message']}", "take it out of the server's files; nothing was written")
    write_text(out, text)
    gone = sorted(r.name for r in find_resources(server / "resources") if r.name in LOCAL_ONLY)
    return {
        "ok": not any(f["level"] == "error" for f in findings),
        "recipe": str(out),
        "bytes": len(text.encode()),
        "steps": len(tasks),
        "resources": count,
        "downloads": [(t.get("src") or t["url"]).removeprefix("https://github.com/") for t in tasks if t["action"].startswith("download")],
        **({"own": own} if own else {}),
        **({"left_out": gone} if gone else {}),
        **({"notes": notes[:12]} if notes else {}),
        "findings": findings,
        "next": f"fivemforge txrecipe run {quote(out)}" + (f" --use {repo.split('@')[0]}={quote(server)}" if own else ""),
    }
