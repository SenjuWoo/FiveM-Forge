"""What was seen working in the real game, and what was only read back and drawn on the PC.

`probe golden` makes one sample of every kind of asset, a person runs it, `probe read` keeps the result here. From then on the answer of a
command that makes such an asset says it was proven, with the date and the build of the game; before that it says it was not.

Two places: knowledge/data/proven.json ships with the forge, proven.json in the home of the forge is this PC's own.
"""
from __future__ import annotations

from . import data
from .util import home, load_json, save_json

# the kind of a sample: what its steps are called in a result, and which commands make such files
KINDS = {
    "map": (("prop", "placed"), {"map": "prop build merge edit density", "minimap": "", "graphics": ""}),
    "car": (("car",), {"vehicle": "new model edit handling livery replace merge split"}),
    "parts": (("car",), {"vehicle": "part kit"}),
    "siren": (("sound",), {"audio": "siren"}),
    "interior": (("interior",), {"map": "mlo"}),
    "seamless": (("interior",), {"map": "open cut"}),
    "instanced": (("interior",), {"map": "place"}),
    "clothing": (("clothing",), {"clothing": "build model texture body merge split replace"}),
    "tattoo": (("tattoo",), {"tattoo": "build"}),
    "weapon": (("weapon",), {"weapon": "new tune patch part merge"}),
    "sound": (("sound",), {"audio": "sounds"}),
    "radio": (("radio",), {"audio": "radio"}),
    "anim": (("anim",), {"anim": "make edit convert"}),
    "page": (("page",), {}),
}
WROTE = ("resource", "path", "files", "folder", "written", "files_changed", "out")   # an answer with one of these made something
FILE = "proven.json"


def _own() -> dict:
    try:
        d = load_json(home() / FILE)
    except (OSError, ValueError):
        return {}
    return d if isinstance(d, dict) else {}


def _shipped() -> dict:
    t = data.table("proven")
    out: dict = {}
    for r in t.rows:
        row = dict(zip(t.columns, r))
        out.setdefault(row.pop("edition"), {})[row.pop("kind")] = row
    return out


def known(edition: str = "legacy") -> dict[str, dict]:
    """{kind: {date, build, forge, steps, person}}; what this PC saw counts more than what was shipped."""
    return {**_shipped().get(edition, {}), **_own().get(edition, {})}


def kind_of(command: str, action: str | None) -> str | None:
    return next((k for k, (_, by) in KINDS.items() if command in by and (by[command] == "" or (action or "") in by[command].split())), None)


def line(command: str, action: str | None, answer: dict) -> str | None:
    """One line for the answer of a command that made an asset."""
    kind = kind_of(command, action)
    if not kind or answer.get("ok") is False or not any(answer.get(k) for k in WROTE) or "proof" in answer:
        return None
    seen = known().get(kind) if command not in ("minimap", "graphics") else None
    if seen:
        return (f"a sample of this kind ({kind}) worked in the game: {seen['date']}, build {seen['build']}, forge {seen['forge']}, {seen['steps']} measurements"
                + (", and a person looked at it" if seen.get("person") else ", nobody looked at it"))
    return "read back on this PC, not proven in the game yet. In the game: fivemforge probe make <resource> --out <name>_probe"


def judged(result: dict) -> dict[str, dict]:
    """The kinds of a run of the golden samples that worked without one failed step: {kind: {...}}"""
    about = result.get("about") or {}
    if about.get("what") != "golden" or not result.get("measured"):
        return {}
    groups: dict[str, list[dict]] = {}
    for s in result["steps"]:
        for kind in _kinds(s):
            groups.setdefault(kind, []).append(s)
    gone = result.get("during")
    if gone:
        for kind in _kinds(gone):
            groups.pop(kind, None)
    date = str(result.get("at", ""))[:10] or "without a date"
    return {k: {"date": date, "build": result.get("build", 0), "forge": about.get("forge", "?"), "steps": sum(not s["step"].startswith("person:") for s in rows),
                "person": any(s["step"].startswith("person:") for s in rows)}
            for k, rows in groups.items() if all(s.get("ok") for s in rows)}


def _kinds(step: dict) -> list[str]:
    """Which samples a step belongs to; the names of the golden samples say it where a kind has several."""
    name, kind = str(step["name"]).lower(), step["kind"]
    if kind == "interior":
        return ["seamless" if name.endswith("_open") else "instanced" if name.endswith("_room") else "interior"]
    if kind == "sound":
        return ["siren" if name in ("slow", "fast") else "sound"]
    if kind == "car":
        return ["car", "parts"] if not str(step.get("step", "")).startswith("tuning") else ["parts"]
    return [k for k, (kinds, _) in KINDS.items() if kind in kinds]


def keep(result: dict) -> dict:
    """Write down what a run proved. -> {proven: [...], not_proven: [...]}; empty for a run of something else."""
    about = result.get("about") or {}
    if about.get("what") != "golden":
        return {}
    good, edition = judged(result), about.get("edition", "legacy")
    if good:
        mine = _own()
        mine.setdefault(edition, {}).update(good)
        save_json(home() / FILE, mine, indent=1)
    return {"proven": sorted(good), "not_proven": sorted(set(KINDS) - set(good)), "edition": edition}


def status() -> dict:
    out = {}
    for edition in ("legacy", "enhanced"):
        have = known(edition)
        out[edition] = {"proven_in_the_game": {k: f"{r['date']}, build {r['build']}, forge {r['forge']}" + (", seen by a person" if r.get("person") else "") for k, r in sorted(have.items())},
                        "only_read_back": [k for k in KINDS if k not in have]}
    return out
