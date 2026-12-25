"""new: start something from a tested template."""
from __future__ import annotations

from pathlib import Path

from .. import scaffold
from ..server import libraries
from ..registry import arg, command
from ..util import ForgeError


@command("new", "Create a resource, framework, map, vehicle pack, clothing pack or server from a tested template", "code",
         args=[arg("kind", nargs="?", help="template; without a name it shows that template's options"),
               arg("name", nargs="?", help="folder and resource name, lower case"),
               arg("--in", dest="parent", default=".", metavar="DIR", help="where to create the folder (default: here)"),
               arg("--set", action="append", default=[], metavar="K=V", help="a template option; repeat it"),
               arg("--force", action="store_true", help="write into an existing folder"),
               arg("--list", action="store_true", help="show the templates, as without arguments")],
         examples=["fivemforge new", "fivemforge new script", "fivemforge new script garage --set framework=qbox --in resources/[local]"])
def new(a) -> dict:
    known = scaffold.kinds()
    if not a.kind or a.list:
        groups = {g: {k: t["summary"] for k, t in known.items() if t["group"] == g} for g in scaffold.GROUPS}
        return {"templates": {g: v for g, v in groups.items() if v}, "next": "fivemforge new <template>"}
    if a.kind not in known:
        raise ForgeError(f"no template {a.kind!r}", f"kinds: {', '.join(known)}", next="fivemforge new")
    t = known[a.kind]
    options = t.get("vars") or {}
    if not a.name:
        return {"template": a.kind, "title": t["title"], "summary": t["summary"], "options": options,
                "next": f"fivemforge new {a.kind} <name>" + "".join(f" --set {k}={v.get('default', '')}" for k, v in options.items())}
    given = {}
    for pair in a.set:
        k, sep, v = pair.partition("=")
        if not sep:
            raise ForgeError(f"expected key=value, got {pair!r}", f"fivemforge new {a.kind} {a.name} --set key=value")
        given[k] = v
    given, note = for_server(options, given, Path(a.parent))
    out = scaffold.create(a.kind, a.name, Path(a.parent), given, a.force)
    return {**out, "note": note} if note else out


def for_server(options: dict, given: dict, folder: Path) -> tuple[dict, str | None]:
    """The options with the framework of the server the folder lies in, when nobody chose one."""
    choices = (options.get("framework") or {}).get("choices")
    core = libraries.core_of(folder) if choices and "framework" not in given else None
    if not core or options["framework"]["default"] == "auto" and core[0] != "own":  # `auto` finds each of the known ones by itself
        return given, None
    if core[0] not in choices:
        note = f"this server runs {core[1]}, and there is no version for it: written for {options['framework']['default']}. "
        return given, note + f"Choices: {', '.join(choices)}"
    mine = {"framework": core[0], **({"core": core[1]} if core[0] == "own" and "core" in options else {})}
    return {**mine, **given}, f"framework={core[0]}, because this server runs {core[1]}; --set framework=<other> for another"
