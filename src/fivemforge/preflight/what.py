"""Which test a change needs, decided by the files that changed: the file says why, and a line of it where the name does not settle it.

    changed(project, since)   -> Change            what would go up now, committed or not: {resource: files}
    needs(res, files)         -> [Need]            cheapest first; [] = nothing to test
    top(needs)                -> "offline"         the highest level among them
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

from .. import reload
from ..dev.files import data_files, is_paper, page_source
from ..luatokens import LuaSyntaxError, tokenize
from ..resources import MANIFESTS, Resource, find_resources, is_resource
from ..server import changes, deploys
from ..util import ForgeError, read_text

LEVELS = ("none", "offline", "server", "game", "players")
MEANS = {
    "none": "nothing of it reaches the game",
    "offline": "no game needed",
    "server": "a real server has to start with it and log no error",
    "game": "a person has to see it in the game",
    "players": "two players have to see it in the game",
}
PAGE = re.compile(r"\.(html?|css|m?js|ts|tsx|jsx|vue|svelte|svg|png|jpe?g|webp|gif|woff2?|ttf|ogg|mp3|wav|webm|mp4|json|wasm)$", re.I)
# What only eyes, ears or hands can judge. The words of the natives; libraries call the same things by similar names.
FEEL = (
    ("a camera", re.compile(r"^(CreateCam\w*|RenderScriptCams|SetCam\w+|SetGameplayCam\w+|SetFollow\w*Cam\w+)$")),
    ("controls", re.compile(r"^(RegisterKeyMapping|IsControl\w+|IsDisabledControl\w+|DisableControlAction|DisableAllControlActions|EnableControlAction|addKeybind)$")),
    ("a prop or person attached to something", re.compile(r"^(AttachEntityTo\w+|AttachVehicleTo\w+|AttachCamTo\w+)$")),
    ("the focus of the mouse", re.compile(r"^(SetNuiFocus\w*)$")),
    ("a movement", re.compile(r"^(TaskPlayAnim\w*|TaskStartScenario\w+|TaskMoveNetwork\w+|TaskSynchronizedScene|progressBar|progressCircle)$")),
    ("an effect", re.compile(r"^(StartParticleFx\w+|StartNetworkedParticleFx\w+|StartScreenEffect|AnimpostfxPlay|SetTimecycleModifier)$")),
    ("something drawn in the world", re.compile(r"^(Draw(?!Notification)\w+|AddBlipFor\w+|CreateObject\w*|CreatePed\w*|CreateVehicle\w*)$")),
    ("a sound", re.compile(r"^(PlaySound\w*|RequestScriptAudioBank)$")),
)
STATE = "a state bag is written"
SOUND = re.compile(r"\.(awc|rel|nametable)$", re.I)       # named by data_file only without their ending, or by their folder
SHARED = (
    ("state that several players see", re.compile(r"^(AddStateBagChangeHandler|GlobalState|a state bag is written)$")),
    ("another player", re.compile(r"^(GetClosestPlayer|GetActivePlayers|getClosestPlayer|getNearbyPlayers|GetPlayersInArea)$")),
    ("an entity that changes its owner", re.compile(r"^(NetworkRequestControlOf\w+|NetworkSetNetworkId\w+|SetNetworkId\w+|NetworkFadeOut\w+)$")),
    ("voice", re.compile(r"^(Mumble\w+|NetworkSetTalkerProximity|setPlayerRadio|setPlayerCall|addPlayerToRadio|addPlayerToCall)$")),
)


@dataclass
class Need:
    level: str
    part: str               # script, server code, page, database, server, asset, feel, players
    why: str
    file: str = ""
    line: int = 0

    def shown(self) -> dict:
        return {"level": self.level, "why": self.why, **({"file": f"{self.file}:{self.line}" if self.line else self.file} if self.file else {})}


@dataclass
class Change:
    project: Path
    since: str = ""
    files: dict[str, list[str]] = field(default_factory=dict)   # resource -> its files, as the resource names them
    at: dict[str, Path] = field(default_factory=dict)           # resource -> its folder
    config: list[str] = field(default_factory=list)             # changed .cfg files of the server itself
    gone: list[str] = field(default_factory=list)               # resources whose folder is not there any more


# ---- what changed ---------------------------------------------------------------------------------------------------------------------


def git_folder(path: Path) -> Path | None:
    """The work copy `path` lies in, without asking git."""
    return next((d for d in (path, *path.parents) if (d / ".git").exists()), None)


def resources_of(project: Path) -> dict[str, Resource]:
    if is_resource(project):
        return {project.name: Resource(project)}
    root = project / "resources" if (project / "resources").is_dir() else project
    return {r.name: r for r in find_resources(root)}


def changed(project: Path, since: str = "") -> Change:
    """Everything that differs from what lies on the server: also what is not committed yet, for the test comes before the commit."""
    out = Change(project)
    if since != "working":
        try:
            out.since = since or deploys.since_for(project, "")
        except ForgeError:
            if since:
                raise
    sets = [changes.read(project, ref) for ref in dict.fromkeys((out.since, "working")) if ref]
    out.since = out.since or "the last commit"
    known = resources_of(project)
    for ch in sets:
        for name in (*ch.files, *ch.deleted):
            res = known.get(ch.resource[name])
            if res is None:
                out.gone += [ch.resource[name]] * (ch.resource[name] not in out.gone)
                continue
            where = (project / name).resolve()
            rel = where.relative_to(res.path).as_posix() if res.path in where.parents else name
            rows = out.files.setdefault(res.name, [])
            rows += [rel] * (rel not in rows)
            out.at[res.name] = res.path
        out.config += [f for f in ch.others if f.endswith(".cfg") and f not in out.config]
    return out


# ---- what that needs ------------------------------------------------------------------------------------------------------------------


def _called(file: Path) -> list[tuple[str, int]]:
    """(name, line) of every word of the code; comments and texts do not count."""
    try:
        tokens, _ = tokenize(read_text(file))
    except (OSError, LuaSyntaxError):
        return []
    return [(STATE if _writes_state(tokens, i) else t.v, t.line) for i, t in enumerate(tokens) if t.t == "name"]


def _writes_state(tokens: list, i: int) -> bool:
    """`x.state:set(..)`, `x.state.key = ..` or `x.state[..] = ..`; reading a state bag needs nobody else."""
    if tokens[i].v != "state" or not i or tokens[i - 1].t != ".":
        return False
    after = tokens[i + 1:i + 40]
    kinds = [t.t for t in after]
    if kinds[:2] == [":", "name"]:
        return after[1].v == "set"
    if kinds[:1] == ["["] and "]" in kinds:
        return kinds[kinds.index("]") + 1:][:1] == ["="]
    return kinds[:3] == [".", "name", "="]


def _seen_in(file: Path, name: str, table, level: str, part: str) -> Need | None:
    for word, line in _called(file):
        for what, rx in table:
            if rx.match(word):
                return Need(level, part, f"uses {what} ({word})", name, line)
    return None


def _loaded(res: Resource) -> dict[str, set[str]]:
    sides = {side: {r["rel"] for r in res.script_files(side) if r["owner"] == res.name} for side in ("client", "server")}
    page = res.manifest.values("ui_page") + res.manifest.values("loadscreen")
    files = {f for pattern in res.manifest.values("file") for f in res.expand(pattern)}
    return {**sides, "files": files | {f for p in page for f in res.expand(p)}}


def _named(res: Resource, loaded: dict, file: str) -> bool:
    """Code of the resource reads this file by its name."""
    last = file.rsplit("/", 1)[-1]
    return any(last in read_text(res.path / f) for f in sorted(loaded["server"] | loaded["client"]) if (res.path / f).is_file())


def needs(res: Resource, files: list[str]) -> list[Need]:
    if res.manifest_path is None:
        return [Need("server", "server", "it has no fxmanifest.lua, so no server starts it")]
    loaded, typed, out = _loaded(res), data_files(res), []
    for file in files:
        if is_paper(file):
            continue
        out += _of_file(res, file, loaded, typed)
    best: dict[tuple, Need] = {}
    for n in out:                       # one reason for each kind is enough
        best.setdefault((n.level, n.part), n)
    return sorted(best.values(), key=lambda n: LEVELS.index(n.level))


def _of_file(res: Resource, file: str, loaded: dict, typed: dict) -> list[Need]:
    low, there = file.lower(), (res.path / file).is_file()
    if file in MANIFESTS:
        return [Need("server", "server", "the manifest decides what is loaded and in which order", file)]
    if low.endswith(".sql"):
        return [Need("offline", "database", "it changes tables", file)]
    kind = reload.kind(file, typed.get(file, "")) if file in typed or low.startswith(("stream/", "stream_enhanced/")) else None
    if kind and kind not in ("script", "manifest"):
        return [Need("game", "asset", reload.rows()[kind]["title"] if kind in reload.rows() else "the game draws it", file)]
    if SOUND.search(low):
        return [Need("game", "asset", "a sound of the game", file)]
    if not there:
        return [Need("server", "server", "the file is gone: something may still load it", file)]
    client, server = file in loaded["client"], file in loaded["server"]
    if client or server:
        out = [Need("offline", "script", "a script changed", file)]
        if server:
            out.append(Need("offline", "server code", "code of the server changed", file))
        seen = _seen_in(res.path / file, file, FEEL, "game", "feel") if client and low.endswith(".lua") else None
        together = _seen_in(res.path / file, file, SHARED, "players", "players") if low.endswith(".lua") else None
        return [*out, *(n for n in (seen, together) if n)]
    if page_source(res, file) or PAGE.search(file) and file in loaded["files"]:
        return [Need("offline", "page", "a page changed", file)]
    if file in loaded["files"] or _named(res, loaded, file):
        return [Need("offline", "script", "the scripts read it", file)]
    return []


def top(rows: list[Need]) -> str:
    return max((n.level for n in rows), key=LEVELS.index, default="none")
