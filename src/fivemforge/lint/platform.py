"""Rules about the server around the resources: server.cfg, secrets, and the official security advisories."""
from __future__ import annotations

import re

from ..server import advisories, cfg, is_server
from . import checker, rule, server_checker

for _id, (_level, _summary, _why) in cfg.RULES.items():
    rule(_id, _level, _summary, _why)
rule("ADVISORY", "error", "this version of the resource has a published security hole",
     "Cfx publishes advisories; servers warn about them and stop starting the resource 7 days after a critical and 30 days after a high one")
rule(
    "RESOURCE-SPACE",
    "warning",
    "resource folder name has spaces; `refresh` drops it while running",
    "FXServer runs a folder with spaces as `%20` (e.g. `some%20map`). Every `refresh` counts it as new and stops the running resource; a map that streams again can crash nearby players.",
)


@server_checker
def server_cfg(rep):
    """Runs when a whole server folder is checked."""
    root = rep.root
    if not root or not is_server(root):
        return
    for f in cfg.check(root, "enhanced" if rep.edition == "enhanced" else "legacy", rep.resources):
        rep.findings.append({"resource": root.name, **f})


@checker
def resource_name(ctx):
    if not any(ch.isspace() for ch in ctx.name):
        return
    encoded = re.sub(r"\s+", "%20", ctx.name.strip())
    suggested = re.sub(r"\s+", "_", ctx.name.strip())
    where = ctx.res.manifest_path.name if ctx.res.manifest_path else ""
    line = 1 if where else 0
    ctx.report(
        "RESOURCE-SPACE",
        where,
        line,
        f"folder `{ctx.name}` has spaces; FXServer runs it as `{encoded}` and `refresh` drops it while running",
        f"rename the folder to `{suggested}` during a server restart (and update any ensure/exports/references)",
    )


@checker
def advisory(ctx):
    if not ctx.res.manifest_path:
        return
    for a in advisories.matches([ctx.res]):
        line = next((e.line for e in ctx.manifest.meta.get("version", [])), 0)
        name = ctx.res.manifest_path.name
        day = f"; servers refuse to start it from {a['blocked_from']}" if a.get("blocked_from") else ""
        if a["state"] == "affected":
            ctx.report(
                "ADVISORY",
                name,
                line,
                f"version {a['version']}: {a['summary']} ({a['severity']}{day})",
                f"update to a version outside {a['affected_versions']}",
                level="error" if a["severity"] in ("critical", "high") else "warning",
            )
        else:
            ctx.report(
                "ADVISORY",
                name,
                line,
                f"an advisory covers {a['affected_versions']}, and the version here cannot be compared: {a['version'] or 'none'}",
                "find out which release this is and write its number as version",
                level="warning",
            )
