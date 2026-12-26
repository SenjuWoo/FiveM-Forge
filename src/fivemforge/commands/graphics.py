"""graphics: server-side visuals, timecycle colour grading, HDR tonemapping and visualsettings.dat."""
from __future__ import annotations

from .. import graphics as gfx
from ..registry import arg, command
from ..util import ForgeError

ACTIONS = {
    "presets": "list built-in lightweight server-side graphics presets and HDR notes",
    "new": "generate a lightweight server-side visuals resource (0.00 ms idle, KVP toggle, tests)",
    "check": "validate timecycle XMLs, visualsettings.dat keys/values and fxmanifest data_file lines",
    "inspect": "summarize a timecycle XML or visualsettings.dat file",
}


@command(
    "graphics",
    "Server-side shading, timecycle colour grading, HDR tonemapping and visualsettings.dat: presets, new, check, inspect",
    "assets",
    args=[
        arg("action", choices=list(ACTIONS), help="; ".join(f"{k}: {v}" for k, v in ACTIONS.items())),
        arg("target", nargs="?", help="new: resource name; check/inspect: file, resource or server folder"),
        arg("--preset", choices=list(gfx.PRESETS), default="clean-rp", help="new: default preset (default clean-rp)"),
        arg("--out", metavar="DIR", help="new: output directory (default: ./<name>)"),
        arg("--limit", type=int, default=25, metavar="N", help="check/inspect: max rows to show (default 25)"),
        arg("--force", action="store_true", help="new: write the generated files over an existing folder"),
    ],
    examples=[
        "fivemforge graphics presets",
        "fivemforge graphics new my_visuals --preset hdr-filmic --out resources/my_visuals",
        "fivemforge graphics check resources/my_visuals",
        "fivemforge graphics inspect resources/my_visuals/timecycle/custom_grade.xml",
    ],
    notes="Lookup valid names: `fivemforge data timecycle-vars` and `fivemforge data visualsettings`. "
    "Guide: `fivemforge guide graphics`.",
)
def graphics(a) -> dict:
    if a.action == "presets":
        return gfx.list_presets()
    if not a.target:
        raise ForgeError(
            f"graphics {a.action} needs a target",
            ACTIONS[a.action],
            next=f"fivemforge graphics {a.action} <path or name>",
        )
    if a.action == "new":
        return gfx.new_resource(a.target, preset=a.preset, out=a.out, force=a.force)
    if a.action == "check":
        return gfx.check_path(a.target, limit=a.limit)
    return gfx.inspect_file(a.target, limit=a.limit)
