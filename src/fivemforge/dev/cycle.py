"""One round of `dev`: a resource changed, so look at its scripts, restart it and read what server and game say.

Nothing restarts while a script does not compile. Resources that carry others (the database, the framework, ox_lib, the forge's own) are
never restarted from here: players lose their session, or the server stops. The answer says what has to be done instead.
"""
from __future__ import annotations

import re
import time
from dataclasses import dataclass, field
from pathlib import Path

from .. import lint
from ..resources import Resource, find_resources, load_order
from ..server import changes, logs, places, quote, settings
from ..server.mailbox import PROTECTED
from ..server.scope import without_ignored
from ..util import ForgeError, fitting, short
from . import files as fs

WHOLE = PROTECTED | {"forge-live", "forge-mailbox"}
PAGE = re.compile(r"cfx-nui-([^/]+)/([^:?)\s]+)[^:)\s]*:(\d+)")


@dataclass
class Scene:
    """One server folder during a session."""
    server: Path
    door: object
    build: bool = False
    edition: str = "legacy"
    whole: set[str] = field(default_factory=set)
    before: dict[str, set[str]] = field(default_factory=dict)   # resource -> the errors of its last round

    @classmethod
    def of(cls, server: Path, door, build: bool = False) -> "Scene":
        named = changes.profile(server).get("full_restart_resources", ())
        return cls(server, door, build, settings(server)["edition"], {n.lower() for n in (*WHOLE, *named)})

    @property
    def root(self) -> Path:
        return Path(self.door.root if self.door else self.server / "resources").resolve()

    def resources(self) -> list[Resource]:
        return without_ignored(self.server, find_resources(self.root))[0]

    def folder(self, res: Resource) -> str:
        """Its name in the lists of files.py."""
        return "resources/" + res.path.relative_to(self.root).as_posix()


def names_in(folder: Path) -> list[str]:
    """The resources of a project that need not have a resources folder."""
    root = folder / "resources" if (folder / "resources").is_dir() else folder
    return [r.name for r in without_ignored(folder, find_resources(root))[0]]


def rounds(scene: Scene, changed: dict[str, dict[str, str]]) -> list[dict]:
    """A round for every resource with changes, dependencies first. `changed` comes from files.by_resource."""
    found = {scene.folder(r): r for r in scene.resources()}
    out = [_server_files(scene, changed[""])] if changed.get("") else []
    order = [scene.folder(r) for r in load_order(list(found.values()))]
    gone = [f for f in changed if f and f not in found]
    for folder in (*gone, *[f for f in order if f in changed]):
        out.append(one(scene, found.get(folder), folder, changed[folder], list(found.values())))
    return [x for x in out if x]


def one(scene: Scene, res: Resource | None, folder: str, files: dict[str, str], everything: list[Resource]) -> dict:
    start, name = time.monotonic(), folder.rsplit("/", 1)[-1]
    todo = fs.plan(res, files, scene.edition) if files else fs.Plan("ensure", refresh=True)
    out: dict = {"ok": True, "resource": name, "changed": _listed(files), "action": "none", "errors": []}
    if todo.build:
        built = _build(res, todo.build) if scene.build else None
        out |= built if built else {"needs": "build", "note": f"{todo.build} holds the source of a page; the game loads the built one"}
    if todo.notes:
        out["note"] = "; ".join(todo.notes)
    if not todo.act:
        if todo.why and "note" not in out:
            out["note"] = todo.why
        return _done(scene, out, start)
    if name.lower() in scene.whole:
        return _done(scene, {**out, "needs": "restart", "note": f"{name} carries other resources; it is not restarted while the server runs"}, start)
    if todo.act == "ensure" and (wrong := unfit(res, everything)):
        return _done(scene, {**out, "ok": False, "errors": wrong, "note": "not restarted: the old version still runs"}, start)
    before = scene.door.state()
    if todo.needs and before["players"]:
        out.update(needs=todo.needs, note=f"not restarted while somebody is in the game. {todo.why}")
        return _done(scene, out, start)
    if refused := scene.door.bring(name, folder.removeprefix("resources/"), todo, before["players"]):
        return _done(scene, {**out, **refused}, start)
    scene.door.said()       # what was printed before belongs to an earlier round
    _act(scene, out, todo, name, files, before, everything)
    out["errors"] += _said(scene, out, res, before["players"])
    out["check"] = _worth_a_look(res, files, everything) if res else []
    if todo.needs:
        out.update(needs=todo.needs, note=f"it runs. Who is in the game later: {todo.why}")
    return _done(scene, out, start)


def _act(scene: Scene, out: dict, todo: fs.Plan, name: str, files: dict, before: dict, everything: list[Resource]) -> None:
    """Restart it, and what fell down with it."""
    lines = (["refresh"] if todo.refresh else []) + [f"{todo.act} {name}"]
    state = scene.door.act(lines, name)
    out["action"] = "stopped" if todo.act == "stop" else "restarted" if "new" not in files.get("fxmanifest.lua", "") else "started"
    if todo.act == "stop":
        out["ok"] = state != "started"
        return
    if state != "started":
        out.update(ok=False, action="tried to start it", state=state or "unknown")
    with_it = list(scene.door.also)
    down = scene.door.state()["down"] - before["down"] - {name}
    down |= {n for n in fs.importers(name, files, everything) if n not in before["down"] and n not in with_it}
    again = [r.name for r in load_order(everything) if r.name in down and r.name.lower() not in scene.whole]
    for other in again:
        scene.door.act([f"ensure {other}"], other)
    if also := list(dict.fromkeys([*with_it, *again])):
        out["restarted_too"] = also
    if left := sorted(n for n in down if n.lower() in scene.whole):
        out.update(ok=False, needs="restart", note=f"{', '.join(left)} depends on it and stopped; the server has to be restarted")
    if out["action"] == "started" and not _in_cfg(scene, name):
        out["note"] = f"it is not in server.cfg yet: add `ensure {name}`, or it is gone after the next start"


def _in_cfg(scene: Scene, name: str) -> bool:
    from ..server import startup
    if not (scene.server / "server.cfg").is_file():
        return True
    try:
        return any(r.name == name for r in startup.read(scene.server, find_resources(scene.root)).order)
    except (ForgeError, OSError):
        return True


# ---- before the restart -------------------------------------------------------------------------------------


def unfit(res: Resource, everything: list[Resource]) -> list[dict]:
    """What keeps the resource from running at all: a script that does not compile, a manifest that cannot be read."""
    bad = [row for row in res.manifest.problems if row["message"].startswith("syntax error")]
    if bad:
        return [_error(res, "manifest", "fxmanifest.lua", bad[0]["line"], bad[0]["message"])]
    rep = lint.Report([res], everything)
    scripts = [f for f in rep.lua(res) if f.sides and not fs.is_paper(f.rel)]
    bad = lint.exact_syntax(scripts)
    return [_error(res, "check", f.rel, *bad[f.path]) for f in scripts if f.path in bad]


def _worth_a_look(res: Resource, files: dict, everything: list[Resource]) -> list[dict]:
    """Errors the checker sees in the changed files (all, when a person asked for the round), such as a name that is not defined.
    They do not keep the resource from running."""
    touched = {f for f in files or res.files if f.endswith((".lua", ".js"))}
    if not touched:
        return []
    try:
        rep = lint.run([res], [r for r in everything if r.name != res.name])
    except (ForgeError, OSError, RecursionError):
        return []
    rows = [f for f in rep.findings if f["level"] == "error" and f["file"] in touched]
    return [{"at": f"{f['file']}:{f['line']}", "text": short(f["message"], 200), **({"fix": short(f["fix"], 200)} if f.get("fix") else {})} for f in rows[:5]]


def _build(res: Resource, folder: str) -> dict | None:
    """Build the page. The files it writes are the next change, and that one restarts the resource."""
    from ..util import run_proc, which
    at = res.path / folder
    tool = next((t for lock, t in (("bun.lock", "bun"), ("bun.lockb", "bun"), ("pnpm-lock.yaml", "pnpm"), ("yarn.lock", "yarn")) if (at / lock).is_file() and which(t)), "npm")
    exe = which(tool)
    if not exe:
        return {"ok": False, "needs": "build", "note": f"{tool} is not installed, so {folder} was not built"}
    if not (at / "node_modules").is_dir():
        return {"ok": False, "needs": "build", "note": f"the packages of {folder} are missing: run `{tool} install` there once"}
    r = run_proc([exe, "run", "build"], cwd=at, timeout=300)
    if r["code"]:
        text = [x for x in (r["stderr"] or r["stdout"]).splitlines() if x.strip()]
        return {"ok": False, "action": "none", "note": f"{folder} does not build", "errors": [{"side": "build", "at": folder, "text": short(" | ".join(text[-6:]), 600)}]}
    return {"action": "built", "note": f"{folder} was built; the restart follows"}


# ---- after the restart --------------------------------------------------------------------------------------


def _said(scene: Scene, out: dict, res: Resource | None, players: int) -> list[dict]:
    server, game = scene.door.said()
    if res and players and scene.door.game_here() and _on_client(res):
        end = time.monotonic() + 2.5
        quiet = time.monotonic()
        while time.monotonic() < end and time.monotonic() - quiet < 0.8:    # the game loads the resource a moment after the server
            time.sleep(0.2)
            more_server, more = scene.door.said()
            if more or more_server:
                game, server, quiet = game + more, server + more_server, time.monotonic()
    elif res and _on_client(res):
        out["not_seen"] = "nobody is in the game on this PC: errors of client scripts and pages show up once somebody is"
    rows = errors_in(scene, server, "server") + errors_in(scene, game, "client")
    if res and players:
        rows += [_error(res, "page", *_page_place(e), e["text"]) for e in scene.door.pages(res.name)]
    return rows


def _on_client(res: Resource) -> bool:
    return bool(res.manifest.values("client_script") or res.manifest.values("shared_script") or res.manifest.values("ui_page"))


def _page_place(event: dict) -> tuple[str, int]:
    m = PAGE.search(event["text"]) or PAGE.search(event["url"])
    return (m[2], int(m[3])) if m else ("", 0)


def errors_in(scene: Scene, lines: list[str], side: str) -> list[dict]:
    """The errors of these lines, each with the place in the code and what it means."""
    rows = []
    for item in logs.problems(lines, 12)["items"]:
        if item["level"] != "error" or item.get("started_later"):
            continue
        row = {"side": side, "text": short(item["text"], 300)}
        if where := places.of(item):
            row["at"] = "{}/{}:{}".format(*where)
            if source := places.source(scene.root, *where):
                row["source"] = source
        if item["count"] > 1:
            row["count"] = item["count"]
        row |= {k: item[k] for k in ("means", "fix") if item.get(k)}
        rows.append(row)
    return rows


def _error(res: Resource, side: str, file: str, line: int, text: str) -> dict:
    row = {"side": side, "at": f"{res.name}/{file}:{line}" if file else res.name, "text": short(text, 300)}
    source = places.around(res.path / file, line) if file and (res.path / file).is_file() else []
    return {**row, **({"source": source} if source else {}), **{k: v for k, v in logs.explain(text).items() if k != "guide"}}


# ---- the answer ---------------------------------------------------------------------------------------------


def _listed(files: dict[str, str]) -> list[str]:
    rows = [f if how == "changed" else f"{f} ({how})" for f, how in files.items()]
    return rows if len(rows) <= 8 else [*rows[:7], f"and {len(rows) - 7} more"]


def _server_files(scene: Scene, files: dict[str, str]) -> dict | None:
    cfg = [f for f in files if f.endswith(".cfg")]
    if not cfg:
        return None
    return {"ok": True, "resource": "", "changed": _listed({f: files[f] for f in cfg}), "action": "none", "needs": "restart", "errors": [], "ms": 0,
            "note": "the server reads its .cfg files when it starts", "next": scene.door.restart}


def _done(scene: Scene, out: dict, start: float) -> dict:
    name, where = out["resource"], quote(scene.server)
    texts = {re.sub(r"\d+", "#", f"{e['side']} {e['text']}") for e in out["errors"]}
    if same := texts & scene.before.get(name, set()):
        out["still"] = f"{len(same)} of these errors were there before this change, too: it did not reach the cause"
    if out["action"] != "none" or out["errors"]:
        scene.before[name] = texts
    out["ok"] = out["ok"] and not out["errors"]
    if not out.get("check"):
        out.pop("check", None)
    if len(out["errors"]) > (n := fitting(out["errors"], None, 8, 4500)):
        out["errors"], out["more_errors"] = out["errors"][:n], len(out["errors"]) - n
    out["ms"] = round((time.monotonic() - start) * 1000)
    need = out.get("needs")
    if need == "restart":
        out["next"] = scene.door.restart
    elif need == "build":
        out["next"] = f"fivemforge dev {where} --build"
    elif need and out["action"] == "none":
        out["next"] = f"fivemforge dev once {name} --server {where}"
    return out
