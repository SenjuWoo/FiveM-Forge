"""Operations shared by the mailbox dispatcher and machine-readable CLI/MCP help."""

from ..util import ForgeError
from .mailqueue import CLIENT_OPS

# Purpose, positional arguments after the connection, and operation-specific flags.
OPERATIONS = {
    "init": ("Create the bridge resource locally", "", "--out --force"),
    "serve": ("Hold one SFTP session for agents", "", "--server --queue"),
    "compare": ("Read remote bytes for a committed update without writing a request or reloading", "", "--server --since --undo --full"),
    "push": ("Verify committed changes, transfer pending files and reload the affected group", "",
             "--server --since --if-head --undo --dry-run --force --full"),
    "reload": ("Restart named resources and their dependents", "RESOURCE [RESOURCE ...]", "--server --refresh --force"),
    "status": ("Check occupancy, bridge and refresh readiness", "", ""),
    "players": ("List connected players", "", ""),
    "console": ("Read recent console messages", "", "--tail"),
    "convar": ("Read a setting, or change it when a value is supplied", "NAME [VALUE]", "--replicated"),
    "client-shot": ("Request a game screenshot from a staff client", "[PLAYER]", "--out --width --force"),
    "client-lua": ("Run a development check on a staff client", "[PLAYER]", "--code"),
    "lua": ("Run a development check on the server", "", "--code"),
    "sql": ("Read the server database", "", "--code"),
}
REQUIRED = {"serve": "--queue", "client-shot": "--out", "client-lua": "--code", "lua": "--code", "sql": "--code"}
EXAMPLES = {
    "init": ["--out ./staging"],
    "serve": ["user@host --base /resources --server . --queue ../session"],
    "compare": ["--server . --since live --queue ../session", "user@host --base /resources --server . --since live"],
    "push": ["--server . --since live --base /resources --dry-run",
             "--queue ../session --server . --since <from_commit> --if-head <to_commit>"],
    "reload": ["shop --queue ../session --server ."],
}


def describe(operation: str | None, options: list[dict]) -> dict:
    menu = "server mailbox"
    if not operation:
        return {"command": menu, "action": "mailbox", "help": "Hosted server operations over SFTP",
                "operations": {k: v[0] for k, v in OPERATIONS.items()},
                "options": [o for o in options if o["name"] in {"--base", "--server", "--port", "--bridge", "--queue", "--test", "--wait"}],
                "examples": ["fivemforge server mailbox push " + EXAMPLES["push"][0]],
                "next": "fivemforge capabilities server mailbox compare"}
    if operation not in OPERATIONS:
        raise ForgeError(f"unknown mailbox operation {operation!r}", "choose from " + ", ".join(OPERATIONS),
                         next="fivemforge capabilities server mailbox")
    description, positional, extra = OPERATIONS[operation]
    flags = set(extra.split())
    connections = []
    if operation != "init":
        flags.update(("--base", "--bridge", "--port", "--test"))
        if operation != "serve":
            flags.add("--wait")
        connections.extend(["user@host --base /resources", "--test <rehearsal-folder> --base resources"])
        if operation in CLIENT_OPS:
            flags.add("--queue")
            connections.append("--queue <signed-in-session> (omit target and connection flags)")
        if operation == "push":
            connections.append("--base /resources --dry-run (local only)")
    fields = [{**o, **({"required": True} if o["name"] == REQUIRED.get(operation) else {})} for o in options if o["name"] in flags]
    prefix = f"{menu} {operation}"
    example = f"user@host {positional} --base /resources".replace("  ", " ")
    if operation in REQUIRED:
        example += f" {REQUIRED[operation]} <value>"
    return {"command": prefix, "action": "mailbox", "operation": operation, "help": description,
            "positional": positional, "connection_choices": connections, "options": fields,
            "examples": [f"fivemforge {prefix} {suffix}" for suffix in EXAMPLES.get(operation, [example])],
            "next": "fivemforge guide live-updates"}
