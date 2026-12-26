"""optimize: unified scorecard for Lua code, NUI, textures, 3D models and streaming vs FiveM quality bars."""
from __future__ import annotations

from .. import optimize as opt
from ..registry import arg, command


@command(
    "optimize",
    "Score a resource or server against FiveM quality bars (code, NUI, textures, models, streaming)",
    "code",
    args=[
        arg("path", help="resource folder or server folder"),
        arg("--edition", choices=["legacy", "enhanced", "both"], default="legacy", help="target edition (default legacy)"),
        arg("--deep", action="store_true", help="inspect inside every model for triangles/LODs/draw calls"),
        arg("--limit", type=int, default=20, metavar="N", help="max top_issues to show (default 20)"),
    ],
    examples=[
        "fivemforge optimize resources/my_shop",
        "fivemforge optimize resources/[cars]/pack --deep",
        "fivemforge optimize server_folder --edition both",
    ],
    notes="Bars and workflow: `fivemforge guide optimization`. Shrink textures: `asset optimize`. Build LODs: `asset lod`.",
)
def optimize(a) -> dict:
    return opt.score(a.path, edition=a.edition, deep=a.deep, limit=a.limit)
