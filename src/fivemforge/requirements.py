"""Manifest runtime constraints. Only supplied evidence can establish a policy or a server native."""
import re

from .resources import locate
from .server import artifacts, cfg, settings, startup
from .util import ForgeError, clip, fitting, rel, short

HASH = re.compile(r"0[xX][0-9a-fA-F]{1,16}")
POLICY = re.compile(r"[a-zA-Z0-9_.-]+")
ORDER = ("fail", "unknown", "pass")


def _number(text):
    return int(text) if re.fullmatch(r"[0-9]{1,10}", text) and int(text) else None


def _build(text):
    if re.fullmatch(r"[A-Za-z][a-zA-Z0-9_]*", text):
        return cfg.game_build(text)
    return _number(text)


def _mode(text):
    return text.lower() if text.lower() in ("on", "legacy", "off") else None


def _fact(config, key, option, value, parse):
    if value is not None:
        fact = parse(value)
        if fact is None:
            raise ForgeError(f"invalid {option}", "give a known name or a positive build number",
                             next="fivemforge guide requirements")
        return fact, option
    if config.missing:
        return None, f"incomplete config (missing exec), supply {option}"
    line = config.get(key)
    if not line:
        return None, f"no {key}, supply {option}"
    source = f"{line.file}:{line.line}"
    fact = parse(line.convar[1])
    return fact, source if fact is not None else f"unrecognized {key} at {source}, supply {option}"


def _installed(server):
    """The build this folder starts, chosen by `server update` or the forge's own; None when no build is installed on this PC."""
    if not server:
        return None
    own = settings(server)
    build = own.get("build")
    if isinstance(build, int) and not isinstance(build, bool):
        return build
    return artifacts.require(own["edition"])[0] if artifacts.installed(own["edition"]) else None


def _evidence(a, config, server=None):
    if any(not HASH.fullmatch(x) for x in a.native):
        raise ForgeError("invalid --native", "give a server native hash like 0xE27C97A0")
    if any(not POLICY.fullmatch(x) for x in a.policy):
        raise ForgeError("invalid --policy", "give a granted policy name like subdir_file_mapping")
    artifact = _number(a.artifact) if a.artifact is not None else None
    if a.artifact is not None and artifact is None:
        raise ForgeError("invalid --artifact", "give a positive FXServer artifact number")
    installed = _installed(server)
    return {
        "server": (artifact, "--artifact") if artifact else (installed, "the build this server folder starts") if installed else (None, "supply --artifact"),
        "gameBuild": _fact(config, "sv_enforceGameBuild", "--game-build", a.game_build, _build),
        "onesync": _fact(config, "onesync", "--onesync", a.onesync, _mode),
        "native": {int(x, 16) for x in a.native},
        "policy": set(a.policy),
    }


def _judge(rule, facts):
    key, _, value = rule[1:].partition(":")
    if rule == "/onesync":
        mode, source = facts[key]
        if not mode:
            return "unknown", source
        return ("fail" if mode == "off" else "pass"), f"{source} = {mode}"
    if key in ("server", "gameBuild"):
        minimum = _number(value) if key == "server" else _build(value)
        if minimum is not None:
            actual, source = facts[key]
            if actual is None:
                return "unknown", f"minimum {minimum}, {source}"
            return ("pass" if actual >= minimum else "fail"), f"{source} = {actual}, minimum {minimum}"
    if (key == "policy" and POLICY.fullmatch(value)) or (key == "native" and HASH.fullmatch(value)):
        if (int(value, 16) if key == "native" else value) in facts[key]:
            return "pass", f"confirmed by --{key}"
        return "unknown", f"no confirmation via --{key}"
    return "unknown", "unrecognized constraint or value"


def report(a):
    root, resources = locate(a.path)
    server = startup.server_of(root)
    config = cfg.parse(server, resources={r.name: r for r in resources}) if server else cfg.Cfg(root)
    facts = _evidence(a, config, server)
    rows = []
    for res in resources:
        manifest = res.manifest
        path = rel(manifest.path, root)
        for key in ("dependency", "dependencie"):
            for entry in manifest.meta.get(key, []):
                if entry.value.startswith("/"):
                    status, evidence = _judge(entry.value, facts)
                    rows.append({"resource": res.name, "where": f"{path}:{entry.line}", "rule": entry.value,
                                 "status": status, "evidence": evidence})
        for problem in manifest.problems:
            rows.append({"resource": res.name, "where": f"{path}:{problem['line']}", "rule": "manifest",
                         "status": "unknown", "evidence": "manifest not fully read, run check"})
    rows.sort(key=lambda row: ORDER.index(row["status"]))
    counts = {s: sum(r["status"] == s for r in rows) for s in ORDER}
    if a.full:
        listing = clip(rows, len(rows))
    else:
        sample = [{k: short(v, 200) if len(v) > 200 else v for k, v in r.items()} for r in rows[:30]]
        limit = fitting(sample, None, 30, size=5300)
        listing = clip(rows, limit, "repeat with --full")
        if listing["items"] != sample[:limit]:
            listing["items"] = sample[:limit]
            listing["more"] = "repeat with --full for unabridged evidence"
    return {
        "ok": not counts["fail"], "resources": len(resources), "counts": counts,
        **listing,
        "checked": "Static manifest constraints against config and supplied facts. Failures first.",
        "not_checked": "Resource startup, effective runtime settings, actual policy grants and native support.",
        "next": "fivemforge guide requirements",
    }
