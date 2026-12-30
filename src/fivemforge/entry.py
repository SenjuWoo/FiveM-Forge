"""What an installed package starts: the command, or with `mcp` the MCP server (`uvx fivem-forge mcp`)."""
from __future__ import annotations

import runpy
import sys


def main() -> int:
    if sys.argv[1:2] == ["mcp"]:
        from .util import ROOT
        server = ROOT / "forge_mcp.py"
        sys.argv = [str(server), *sys.argv[2:]]
        runpy.run_path(str(server), run_name="__main__")
        return 0
    from .cli import main as cli
    return cli()
