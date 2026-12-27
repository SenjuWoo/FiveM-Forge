"""Read runtime constraints without starting a server."""
from ..registry import arg, command


@command("requirements", "Compare manifest runtime dependencies with server.cfg and supplied facts", "server",
         args=[arg("path", help="a resource, resources folder or server"),
               arg("--artifact", help="target FXServer artifact number"),
               arg("--game-build", help="target game build number or name, overrides sv_enforceGameBuild"),
               arg("--onesync", choices=["on", "off", "legacy"], help="target state awareness mode, overrides onesync"),
               arg("--policy", action="append", default=[], help="granted policy, repeat for more"),
               arg("--native", action="append", default=[], help="supported server native hash (0x...), repeat for more"),
               arg("--full", action="store_true", help="every requirement with unabridged evidence")],
         examples=["fivemforge requirements ./server", "fivemforge requirements ./demo --artifact 4500 --game-build h4 --onesync on"])
def preflight(a):
    from .. import requirements

    return requirements.report(a)
