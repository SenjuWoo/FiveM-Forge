"""ui: a resource's NUI page or loading screen in a real browser, played through and looked at."""

from __future__ import annotations

import json
import re
import shlex
from pathlib import Path

from .. import frameworks, simrun, uihost, uiicons, uimap, uiplay, uireport, uishot, uisteps
from ..registry import arg, command, component
from ..resources import locate
from ..util import ForgeError, home, write_text
from .testing import FRAMEWORK_ARG, LIB_ARG

component(
    "browser",
    "ui: screenshots and checks in Chromium 144, the version of the client on GTA V Legacy",
    lambda: uishot.probe("legacy"),
    size="110 MB",
    default=True,
)(lambda **_: uishot.install("legacy"))
component(
    "browser-enhanced",
    "ui --edition enhanced: the same in Chromium 103, the version of the client on GTA V Enhanced",
    lambda: uishot.probe("enhanced"),
    size="190 MB",
)(lambda **_: uishot.install("enhanced"))


@command(
    "ui",
    "Open a resource's page as FiveM does, play scenarios, check layout, contrast, focus and cost, take screenshots",
    "code",
    args=[
        arg("path", nargs="?", default=".", help="the resource; or `icons <words>` to find a line icon, `wear <look> --into <resource>` to change the look of a page, `map --into <resource>` for the city map of your own game"),
        arg("scenario", nargs="*", help="only these scenarios: names from tests/ui, or JSON files (default all)"),
        arg("--send", action="append", default=[], metavar="JSON", help="no scenario file: send this message and take a picture; repeat it"),
        arg(
            "--command",
            dest="commands",
            action="append",
            default=[],
            metavar="CMD",
            help="no scenario file: run this client command live and take a picture; repeat it",
        ),
        arg("--new", action="store_true", help="write a first scenario to tests/ui from what the client script registers"),
        arg("--record", metavar="FILE", help="save a live scenario as a plain one, with the messages and answers of the real script"),
        arg(
            "--page",
            metavar="RESOURCE",
            help="with --command: the page of another resource the script uses, such as ox_lib for menus and dialogs (default when it has no page)",
        ),
        arg("--loadscreen", action="store_true", help="the loadscreen page instead of ui_page"),
        arg("--size", action="append", default=[], metavar="WxH", help="screen size; repeat it (default 1920x1080, 1280x720, 3440x1440, 3840x2160)"),
        arg("--look", metavar="LOOK", help=f"see a page of the kit in another look without changing it: {', '.join(uihost.looks())}, or all"),
        arg("--scene", metavar="SCENE", help=f"what is behind the page: {', '.join(uihost.SCENES)}, or your own screenshot"),
        arg("--host", choices=list(uihost.HOSTS), help="show the page as an app inside this phone; frame: any phone"),
        arg("--hz", metavar="LIST", help="look at the same moment at these picture rates, 60,144,240; without it only pages that draw all the time are compared; 0 never"),
        arg("--into", metavar="RESOURCE", help="icons, wear: the resource that gets them"),
        arg(
            "--edition",
            choices=["legacy", "enhanced", "both"],
            default="legacy",
            help="enhanced: Chromium 103 when it is set up, and callbacks between resources are blocked; both: one after the other, and what looks different",
        ),
        arg("--reduced-motion", action="store_true", help="as a player who turned animations off"),
        arg("--online", action="store_true", help="let remote files load; they are still reported"),
        arg("--out", metavar="DIR", help="folder for the pictures"),
        arg("--baseline", metavar="DIR", help="compare individual screenshots with a previous --out folder"),
        arg("--max-change", type=float, metavar="PERCENT", help="with --baseline: exit 1 for missing, resized or over-budget shots (0–100)"),
        arg("--force", action="store_true", help="write over pictures in --out that the forge did not make"),
        arg("--limit", type=int, default=20, metavar="N", help="findings and comparison rows to print (default 20)"),
        arg("--browser", metavar="EXE", help="a Chrome, Edge or headless shell to use"),
        FRAMEWORK_ARG,
        LIB_ARG,
    ],
    examples=[
        "fivemforge ui resources/[local]/shop",
        "fivemforge ui . buy --size 1920x1080",
        "fivemforge ui . --baseline before --out after --max-change 0.5",
        "fivemforge ui . --command shop",
        "fivemforge ui . --look all --size 1920x1080",
        "fivemforge ui icons car wheel",
        "fivemforge ui icons add car key --into resources/my_garage",
        "fivemforge ui wear noir --into resources/my_garage",
        'fivemforge ui . --send \'{"action":"open"}\'',
    ],
    notes="Look at the pictures in look_at before you call a UI done. Exit 1 when a step fails or a finding is an error. Scenario format: fivemforge guide ui",
)
def ui(a) -> dict:
    if a.path in EXTRAS and not Path(a.path).is_dir():
        return EXTRAS[a.path](a)
    if a.into:
        raise ForgeError("--into belongs to `ui icons add`, `ui wear` and `ui map`", "fivemforge ui icons add car key --into resources/my_garage")
    root, found = locate(a.path)
    if len(found) > 1:
        pages = [r for r in found if r.manifest.first("ui_page") or r.manifest.first("loadscreen")]
        if len(pages) != 1:
            raise ForgeError(
                f"{len(found)} resources below {root.name}, {len(pages)} with a page",
                "give one resource" + (f": {', '.join(r.path.relative_to(root).as_posix() for r in pages[:8])}" if pages else ""),
            )
        found = pages
    res = found[0]
    out = Path(a.out).resolve() if a.out else home() / "ui" / res.name
    baseline = None
    if a.baseline is not None or a.max_change is not None:
        from .. import uidiff

        baseline = uidiff.prepare(a, out)
    m = res.manifest
    loading = a.loadscreen or not m.first("ui_page") and bool(m.first("loadscreen"))
    pages = m.values("loadscreen" if loading else "ui_page")
    if not pages and a.commands and not a.page:
        a.page = "ox_lib"
    if not pages and not a.page and not any(s.get("page") for s in uireport.load_scenarios(res, a.scenario)):
        raise ForgeError(
            f"{res.name} has no {'loadscreen' if loading else 'ui_page'}",
            f"add {'loadscreen' if loading else 'ui_page'} 'web/index.html' and the files to files{{}}, "
            f"or `fivemforge new {'loading-screen' if loading else 'ui'} <name>`"
            + ("" if loading else "; menus and dialogs of ox_lib: --command <the command that opens them>"),
            next=f"fivemforge guide {'loading-screen' if loading else 'ui'}",
        )
    if not loading and len(pages) > 1:
        raise ForgeError(f"{res.name} has {len(pages)} ui_page entries: FiveM then opens none of them", "keep one ui_page")
    if a.new:
        return _new(res, loading, a.path)
    if a.send or a.commands:
        if a.scenario:
            raise ForgeError(
                "--send and --command are for a run without scenario files", "leave the names out, or put the messages into the scenario"
            )
        steps = [{"send": _message(x)} for x in a.send] + [{"command": x} for x in a.commands]
        scenarios = [
            {
                "name": "adhoc",
                "title": " + ".join(a.commands + a.send)[:80],
                **({"page": "loadscreen"} if loading else {"page": a.page} if a.page else {}),
                **({"live": True} if a.commands else {}),
                "steps": [*steps, {"wait": 500}, {"shot": "shown"}],
            }
        ]
    else:
        scenarios = uireport.load_scenarios(res, a.scenario, loading)
        if not a.scenario:
            scenarios = [s for s in scenarios if (s.get("page") == "loadscreen") == loading or not a.loadscreen]
        if (a.look == "all" or a.host) and not a.scenario:  # a live scenario shows the same views seven times; inside a phone the script opens nothing
            scenarios = [s for s in scenarios if not s.get("live")] or scenarios
    first = not scenarios
    if first:
        scenarios = [uisteps.checked(uireport.starter(res, loading), "first-look")]
    if a.record and not any(s.get("live") for s in scenarios):
        raise ForgeError("--record needs a live scenario", 'add "live": true to it, or use --command', next="fivemforge guide ui-scenarios#live")
    if a.record and len(scenarios) > 1:
        raise ForgeError(f"--record saves one scenario, {len(scenarios)} would run", f"name one of {', '.join(s['name'] for s in scenarios)}")
    search = next((d for d in (root, *root.parents) if d.name == "resources"), None)
    others, _ = simrun.with_dependencies([res], ([search] if search else []) + [Path(x) for x in a.lib] + frameworks.library_dirs(a.framework), [])
    known = {r.name for r in others if r.manifest.first("ui_page")}
    for s in scenarios:
        if s.get("page", "loadscreen") != "loadscreen" and s["page"] not in known:
            raise ForgeError(
                f"scenario {s['name']}: no resource {s['page']} with a page among the dependencies of {res.name}",
                f"there is {', '.join(sorted(known)) or 'none'}",
            )
    if a.host and loading:
        raise ForgeError("a loading screen is no app of a phone", "leave --host out")
    if a.host == "npwd" and not (res.path / uihost.NPWD_APP).is_file():
        raise ForgeError(f"{res.name} has no {uihost.NPWD_APP}, the file npwd runs", "`fivemforge new phone-app` writes one: take it over", next="fivemforge guide phone-apps")
    if a.look and a.look != "all" and a.look not in uihost.looks():
        raise ForgeError(f"no look {a.look!r}", f"looks: {', '.join(uihost.looks())}, or all", next="fivemforge guide ui-looks")
    if a.look and not (res.path / "web/kit/look.css").is_file():
        raise ForgeError(f"{res.name} was not made with the page kit, so it has no look to exchange", "fivemforge new page <name> --look noir starts one that has")
    several = [("look", x) for x in uihost.looks()] if a.look == "all" else [("edition", x) for x in ("legacy", "enhanced")] if a.edition == "both" else []
    if several and (baseline or a.record):
        raise ForgeError(f"--{several[0][0]} {'all' if a.look == 'all' else 'both'} does not go together with --baseline or --record", "run it once for each")

    def run(folder: Path, look: str | None, edition: str) -> dict:
        return uireport.play(
            res,
            others,
            scenarios,
            [_size(x) for x in a.size] or ([(1920, 1080)] if several else uiplay.SIZES),
            folder,
            exe=a.browser,
            edition=edition,
            online=a.online,
            libs=a.lib,
            framework=a.framework,
            reduced=a.reduced_motion,
            record=Path(a.record) if a.record else None,
            force=a.force,
            own=not a.out,
            baseline=baseline,
            rates=_rates(a.hz) if not several else (),
            host=a.host,
            look=look,
            scene=a.scene,
        )

    if several:
        return uireport.side_by_side({x: run(out / x, x if kind == "look" else a.look, x if kind == "edition" else a.edition) for kind, x in several}, several[0][0], out, a.limit)
    rep = run(out, a.look, a.edition)
    if len(rep["findings"]) > a.limit:
        rep["not_shown"] = f"{len(rep['findings']) - a.limit} more findings: --limit {len(rep['findings'])}"
        rep["findings"] = rep["findings"][: a.limit]
    if a.record and rep["scenarios"][0]["ok"]:
        rep["recorded"] = a.record
    where = shlex.quote(a.path) if re.search(r"[^\w./\[\]:\\-]", a.path) else a.path
    if first:
        rep["next"] = f"fivemforge ui {where} --new writes a scenario you can extend: clicks, keys, expected state"
    if baseline:
        uidiff.compact(rep, a.limit)
    return rep


def _rates(text: str | None) -> tuple[int, ...] | None:
    if text is None:
        return None
    try:
        rates = tuple(int(x) for x in re.split(r"[,\s]+", text.strip()) if x)
    except ValueError:
        rates = (-1,)
    if rates == (0,):
        return ()
    if not rates or not all(20 <= x <= 500 for x in rates):
        raise ForgeError(f"--hz {text!r} is no list of picture rates", "--hz 60,144,240, each between 20 and 500; --hz 0 leaves the comparison out")
    return rates


def _into(a) -> Path:
    if not a.into:
        raise ForgeError("which resource?", f"add --into <resource>: fivemforge ui {a.path} {' '.join(a.scenario)} --into resources/my_garage")
    _, found = locate(a.into)
    if len(found) != 1:
        raise ForgeError(f"{a.into} holds {len(found)} resources", "give one of them")
    return found[0].path


def _icons(a) -> dict:
    if a.scenario[:1] == ["add"]:
        if len(a.scenario) < 2:
            raise ForgeError("which icons?", "fivemforge ui icons add car key --into resources/my_garage", next="fivemforge ui icons car")
        return {**uiicons.add(_into(a), a.scenario[1:]), "next": f"fivemforge ui {a.into}"}
    return uiicons.find(" ".join(a.scenario), a.limit)


def _wear(a) -> dict:
    if len(a.scenario) != 1:
        raise ForgeError("which look?", f"fivemforge ui wear <look> --into <resource>; looks: {', '.join(uihost.looks())}", next="fivemforge guide ui-looks")
    return {"ok": True, **uihost.wear(a.scenario[0], _into(a)), "next": f"fivemforge ui {a.into}"}


def _map(a) -> dict:
    return uimap.put(_into(a))


EXTRAS = {"icons": _icons, "wear": _wear, "map": _map}


def _message(text: str):
    try:
        return json.loads(text)
    except ValueError as e:
        raise ForgeError(f"--send is not JSON: {e}", """quote it: --send '{"action":"open"}'""") from e


def _size(text: str) -> tuple[int, int]:
    m = re.fullmatch(r"(\d{3,5})[xX](\d{3,5})", text)
    if not m or not (640 <= int(m[1]) <= 7680 and 360 <= int(m[2]) <= 4320):
        raise ForgeError(f"not a screen size: {text!r}", "like 1920x1080, between 640x360 and 7680x4320")
    return int(m[1]), int(m[2])


def _new(res, loading: bool, path: str) -> dict:
    s = uireport.starter(res, loading)
    name = "loading" if loading else re.sub(r"\W+", "-", s["title"]).strip("-").lower() or "open"
    dest = res.path / "tests" / "ui" / f"{name}.json"
    if dest.exists():
        raise ForgeError(f"tests/ui/{name}.json exists", "extend it, or rename it first", next="fivemforge guide ui-scenarios")
    write_text(dest, uireport.written(s) + "\n")
    out = {
        "wrote": str(dest),
        "scenario": s,
        "callbacks_the_script_registers": sorted(uireport.registered(res) or []),
        "messages_it_sends": uireport.actions(res),
        "commands": uireport.commands(res),
    }
    out["next"] = f"add steps (click, press, see, called), then fivemforge ui {path} {name}"
    return out
