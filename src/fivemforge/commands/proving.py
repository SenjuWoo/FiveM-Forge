"""real and probe: proof on the genuine runtime, the server's without a key and the game's with a person."""
from __future__ import annotations

from pathlib import Path

from .. import audit, realrun
from ..registry import arg, command
from ..resources import locate
from ..server import is_server, quote
from ..staging import pairs
from ..util import ForgeError, fitting


def _alone(path: str):
    root, found = locate(path)
    if len(found) != 1:
        raise ForgeError(f"{path} holds {len(found)} resources; the genuine runtime takes one at a time", "give the folder of one resource",
                         next=f"fivemforge boot {path}")
    return found[0]


def _together(res, needs: list[str], path: str) -> ForgeError:
    """Why a resource with dependencies cannot run here, and the two ways that can run it."""
    server = next((p for p in res.path.parents if is_server(p)), None)
    at = quote(server) if server else "<server>"
    return ForgeError(
        f"{res.name} needs {', '.join(needs)}. Without a licence key the genuine server only starts in monitor mode, and that holds one resource",
        "take the simulator, or a local server with the person's own key: see ways",
        next=f"fivemforge boot {path}",
        ways={
            "simulator": f"`fivemforge boot {path}` and `fivemforge test {path}`: with its dependencies and with players, no key; Lua only",
            "genuine server": [
                *([] if server else [f"fivemforge server create {at}, and put {res.name} into its resources"]),
                f"fivemforge live install {at}", f"fivemforge server start {at}", f"fivemforge live restart {res.name}",
            ],
            "key": "the person writes their own key into secrets.cfg of that server before the start; nobody needs to be in the game for "
            "`live restart`, `live errors` and `live lua`",
        },
    )


@command(
    "real",
    "Run a resource's server scripts (Lua, JS, C#) in the genuine FXServer, without a licence key",
    "code",
    args=[
        arg("path", nargs="?", default=".", help="one resource; it must not need another one"),
        arg("--seconds", type=float, default=3, metavar="S", help="real seconds to let it run after the start (default 3, at most 120)"),
        arg("--run", action="append", default=[], metavar="CMD", help="console command to run; repeat it"),
        arg("--lua", action="append", default=[], metavar="CODE", help="Lua to run inside the resource, its result is printed; repeat it"),
        arg("--set", action="append", default=[], metavar="NAME=VALUE", help="convar; repeat it"),
        arg("--compare", action="store_true", help="also run it in the simulator, which runs Lua only, and list what the two print differently"),
        arg("--network", action="store_true", help="let requests out to the internet (default: only to this PC)"),
        arg("--trust", action="store_true", help="run it although `audit` finds something serious"),
        arg("--log", type=int, default=30, metavar="N", help="last console lines to show"),
        arg("--full", action="store_true", help="every error, every difference and these console lines whole"),
        arg("--build", type=int, metavar="N", help="another installed server build"),
    ],
    examples=[
        "fivemforge real resources/[local]/shop",
        "fivemforge real shop --lua \"exports.monitor:price('water')\"",
        "fivemforge real shop --compare",
    ],
    notes="The code runs for real, with your rights on this PC. The server is in monitor mode, the mode of txAdmin: one resource, called `monitor`, "
    "no players, no entities, no state bags. With --network the server also sends txAdmin's own registration request to cfx.re. "
    "Players and several resources: fivemforge boot. More: fivemforge guide proof",
)
def real(a) -> dict:
    res = _alone(a.path)
    if not 0 < a.seconds <= 120:
        raise ForgeError(f"--seconds {a.seconds:g} is out of range", "1 to 120")
    if not res.scripts("server"):
        raise ForgeError(f"{res.name} has no server scripts", "client scripts run in the simulator, or in the game", next=f"fivemforge boot {a.path}")
    needs = [d for d in res.dependencies() if d != res.name]
    if needs:
        raise _together(res, needs, a.path)
    if not a.trust:
        bad = [f for f in audit.scan(res.path).findings if f["level"] in ("critical", "high")]
        if bad:
            raise ForgeError(
                f"not started: {bad[0]['file']}:{bad[0]['line']}: {audit.RULES[bad[0]['rule']][1]}",
                "read it first; --trust runs it anyway",
                next=f"fivemforge audit {a.path}",
            )
    convars = pairs(a.set)
    raw = realrun.run(res, a.seconds, convars, a.run, a.lua, a.network, a.build)
    seen = realrun.read(raw, res.name)
    if not seen["done"] and not seen["errors"]:
        end = f"ended by itself, exit code {raw['code']}" if raw["ended"] == "exit" else f"gave no answer within {raw['seconds']:.0f} s"
        seen["errors"].append({"where": f"{res.name}@server", "kind": "crash" if raw["ended"] == "exit" else "hang", "message": f"the server {end}",
                               "trace": "\n".join(seen["log"][-6:])})
    for x in res.manifest.odd[:1]:
        seen["errors"].insert(
            0,
            {
                "where": f"{res.manifest_path.name}:{x['line']}",
                "kind": "manifest",
                "message": f"`{x['name']}` gets {x['value']}: this server reads nothing below that line",
                "fix": f"fivemforge check {a.path}",
            },
        )
    out = {
        "ok": not seen["errors"] and all(x["ok"] for x in seen["lua"]),
        "engine": f"FXServer {raw['build']}, monitor mode",
        "seconds": raw["seconds"],
    }
    for k in ("errors", "lua"):
        if seen[k]:
            out[k] = seen[k] if a.full else seen[k][:20]
    if a.compare:
        sim = realrun.simulate(res, a.seconds, convars, a.run, a.lua)
        d = realrun.differences(seen, sim)
        most = len(d["different"]) if a.full else 15
        out["compare"] = {"same_lines": d["same"], "different": d["different"][:most],
                          **({"not_shown": f"{len(d['different']) - most} more: --full"} if len(d["different"]) > most else {})}
        ours, theirs = {e["message"] for e in seen["errors"] if e["kind"] != "command"}, {e["message"] for e in sim["errors"]}
        out["compare"].update({k: sorted(v)[:10] for k, v in (("errors_only_real", ours - theirs), ("errors_only_simulator", theirs - ours)) if v})
        other = [f["rel"] for f in res.script_files("server") if not f["rel"].endswith(".lua")]
        if other:
            out["compare"]["simulator_skips"] = other[:10]
    log = seen["log"][-a.log:] if a.log > 0 else []
    if log:
        out["log"] = log if a.full else log[-fitting(log[::-1], None, len(log), 3500):]
    blocked = {h: n for h, n in raw["asked"].items() if h not in realrun.OWN_HOSTS}
    if blocked:
        out["not_let_out"] = {**blocked, "why": "requests stay on this PC; --network lets them out"}
    own = realrun.names_itself(res)
    if own:
        out["note"] = f"here the resource is called monitor, so these lines do not find it: {', '.join(own[:8])}"
    out["not_checked"] = realrun.LIMITS
    return out


ACTIONS = {
    "golden": "one small asset of every type the forge makes, in one test resource with a checklist",
    "make": "a copy of your resource that tests itself in the game, with or without a server",
    "run": "load every asset of a resource in the game of a player who is on your test server (needs `live install`)",
    "read": "what a run found and what to do about it: a result.json, a client log, or without a path the newest log of this PC; --out writes a page",
    "proven": "which kinds of assets were seen working in the game, and which were only read back on a PC",
}


@command(
    "probe",
    "Prove in the real game that assets load: " + ", ".join(ACTIONS),
    "assets",
    args=[
        arg("action", choices=list(ACTIONS), help="; ".join(f"{k}: {v}" for k, v in ACTIONS.items())),
        arg("path", nargs="?", help="make, run: the resource; read: the result"),
        arg("--out", metavar="DIR", help="golden, make: folder of the test resource; its name becomes the name of the resource. read, run: a page with all measurements and pictures"),
        arg("--only", action="append", default=[], metavar="TYPE", help="golden: only this type; repeat it"),
        arg("--edition", choices=["legacy", "enhanced"], default="legacy", help="golden: which game the files are for"),
        arg("--server", metavar="DIR", help="run: server folder (default: the one you are in, else the one started last)"),
        arg("--player", type=int, metavar="ID", help="run: in whose game (default the first player)"),
        arg("--pictures", metavar="DIR", help="run: also take a picture of every asset in the game"),
        arg("--full", action="store_true", help="read, run: every failure and every measured value"),
        arg("--force", action="store_true", help="golden, make: replace a folder that this command made; read, run: write over a page of somebody else"),
    ],
    examples=[
        "fivemforge probe golden --out forge_golden",
        "fivemforge probe make resources/[cars]/mycar --out mycar_probe",
        "fivemforge probe read --out report",
        "fivemforge probe proven",
        "fivemforge probe run resources/[cars]/mycar --server myserver --pictures shots",
    ],
    notes="A person starts the game; the forge never does. The test resource moves the player around, so it works only without a server or "
    "on one with up to 10 slots. More: fivemforge guide proof",
)
def probing(a) -> dict:
    from .. import golden, probe, probe_reading, proven
    from ..server import locate_server, quote

    def told(d: dict) -> dict:
        page = {"page": probe_reading.report(d, Path(a.out), a.force)} if a.out else {}
        kept = proven.keep(d)
        return {**probe_reading.read(d, a.full), **page, **({"golden": kept} if kept else {})}

    if a.action == "proven":
        return {**proven.status(), "means": "a kind counts when every measurement of its golden sample was right in the game", "next": "fivemforge probe golden --out forge_golden"}
    if a.action == "read":
        file, d = probe_reading.load(a.path)
        return {"from": str(file), **told(d)}
    if a.action in ("make", "run") and not a.path:
        raise ForgeError(f"probe {a.action} needs a resource", ACTIONS[a.action], next="fivemforge probe --help")
    if a.action == "run":
        res = _alone(a.path)
        server = locate_server(a.server)
        probe.servers_ready(server)
        file, d = probe.drive(server, res.path, a.player, Path(a.pictures) if a.pictures else None)
        return {"result": str(file), **told(d)}
    if not a.out:
        raise ForgeError(
            f"probe {a.action} needs --out", "a new folder for the test resource, for example --out forge_golden", next="fivemforge probe --help"
        )
    if a.action == "golden":
        made = golden.build(a.out, a.only, a.edition, a.force)
    else:
        made = probe.make(_alone(a.path).path, a.out, a.force)
    return {**made, "not_tested": "nothing of this ran in the game yet; that is what the steps are for", "next": f"fivemforge check {quote(a.out)}"}
