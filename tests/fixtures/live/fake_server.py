"""Stands in for FXServer in tests: the same console lines, commands and HTTP answers, nothing else.

python fake_server.py [+set ...] +exec server.cfg      in a server folder
A line `-- fake: SCRIPT ERROR ...` in a server.lua is printed when that resource starts; $LINE becomes its number. Resources that declare
a dependency stop with it.
What it does is steered by `set fake_mode "<mode>"` in server.cfg: ready (default), fatal, hang, deaf (ignores quit).
"""
import json
import re
import socket
import socketserver
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HERE = Path.cwd()
CFG = (HERE / "server.cfg").read_text(encoding="utf-8")
MODE = (re.search(r'fake_mode "(\w+)"', CFG) or [0, "ready"])[1]
PORT = int(re.search(r'endpoint_add_tcp "127\.0\.0\.1:(\d+)"', CFG)[1])
started = re.findall(r"(?m)^ensure ([\w-]+)$", CFG)
stopped = []
SHOT = "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=="
players = [{"id": 1, "name": "Dev", "ping": 5, "fivem": "fivem:1"}]
log = []
token = ""


def home(name: str) -> Path | None:
    return next((p for p in HERE.glob("resources/**/" + name) if (p / "fxmanifest.lua").is_file()), None)


def load(name: str) -> None:
    """A resource starts: forge-live reads its token then, and only then."""
    global token
    if name in stopped:
        stopped.remove(name)
    if name not in started:
        started.append(name)
    say("resources", f"Started resource {name}")
    script = (home(name) or HERE) / "server.lua"
    for n, line in enumerate(script.read_text(encoding="utf-8").splitlines() if script.is_file() else (), 1):
        if line.startswith("-- fake: "):
            say(f"script:{name}", line[9:].replace("$LINE", str(n)))
    p = HERE / "resources/[dev]/forge-live/token.txt"
    if name == "forge-live" and p.is_file():
        token = p.read_text().strip()


def say(channel: str, text: str) -> None:
    line = f"\x1b[38;5;83m[{channel:>27}]\x1b[0m {text}"
    log.append(f"[{channel}] {text}")
    print(line, flush=True)


def halt(name: str) -> None:
    if name in stopped:
        return
    say("resources", f"Stopping resource {name}")
    stopped.append(name)
    for other in [x for x in started if x != name and x not in stopped]:
        p = home(other)
        if p and re.search(rf"dependency '{name}'", (p / "fxmanifest.lua").read_text(encoding="utf-8")):
            halt(other)


def command(line: str) -> None:
    word, _, rest = line.strip().partition(" ")
    if word in ("ensure", "start", "restart"):
        if rest == "gone":
            say("citizen-server-impl", f"Couldn't find resource {rest}.")
            return
        if rest in started:
            halt(rest)
        load(rest)
        if rest == "broken":
            say("script:broken", "SCRIPT ERROR: @broken/server.lua:3: attempt to index a nil value (global 'Shop')")
    elif word == "stop":
        halt(rest)
    elif word == "say":
        say("script:shop", rest)
    elif word == "quit":
        if MODE != "deaf":
            say("citizen-server-impl", "Server shutting down")
            time.sleep(0.1)
            sys.stdout.flush()
            __import__("os")._exit(0)
    elif word == "profiler" and rest.startswith("saveJSON "):
        def e(name, ph, ts, cat="blink.user_timing"):
            return {"name": name, "ph": ph, "ts": ts, "tid": 1, "pid": 1, "cat": cat}
        rows = []
        for t in range(10):
            at = t * 50_000
            rows += [
                e("BeginFrame", "I", at, "disabled-by-default-devtools.timeline.frame"),
                e("tick (shop)", "B", at + 10),
                e("tick (shop)", "E", at + 2010),
            ]
        (HERE / rest[9:]).write_text(json.dumps({"traceEvents": rows}), encoding="utf-8")


class Server(ThreadingHTTPServer):
    def server_bind(self):
        """Without the search for the name of this PC: on a Mac without one it takes half a minute."""
        socketserver.TCPServer.server_bind(self)
        self.server_name, self.server_port = self.server_address[:2]


class Http(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def reply(self, status: int, value) -> None:
        body = json.dumps(value).encode()
        self.send_response(status)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        self.reply(200, {"clients": 0, "sv_maxclients": "8", "hostname": "fake", "resources": started, "server": "FXServer-fake", "vars": {}})

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if not self.path.startswith("/forge-live/") or not token:
            return self.reply(404, {})
        if self.headers.get("X-Forge-Token") != token:
            return self.reply(401, {"error": "wrong token"})
        op = self.path.rsplit("/", 1)[1]
        if op == "command":
            at = len(log)
            for line in body["line"].split("\n"):
                command(line)
            name = body.get("resource")
            result = {"lines": log[at:], "state": "missing" if name == "gone" else "stopped" if name in stopped else "started"}
        elif op == "log":
            result = {"lines": log[body["cursor"] :], "cursor": len(log)}
        elif op == "status":
            here = json.loads((HERE / "players.json").read_text()) if (HERE / "players.json").is_file() else len(players)
            result = {"players": here, "uptime": int(time.monotonic()), "not_started": stopped}
        elif op == "players":
            result = {"players": players}
        elif op == "entities":
            result = {"count": {"vehicle": 1}, "entities": [{"net": 5, "kind": "vehicle", "model": 970598228, "asked": body}]}
        elif op == "shot":
            result = {"image": SHOT, "width": 1, "height": 1, "player": 1, "pos": {"x": 0, "y": 0, "z": 0}}
        elif op == "lua" and body["code"] == "bad":
            result = {"error": "live:1: bad"}
        elif op == "lua":
            result = {"values": [body]}
        elif op == "tp":
            return self.reply(200, {"ok": False, "error": "no player is connected"})
        else:
            result = {"asked": body, "frames": 300, "changed": {}, "fields": {}, "model": "SULTAN"}
        self.reply(200, {"ok": True, "result": result})


def main() -> None:
    say("citizen-server-impl", "Scanning resources.")
    say("citizen-server-impl", f"Found {len(started)} resources.")
    if MODE == "fatal":
        print("\x1b[91mError: \x1b[0mthe licence key is not valid", flush=True)
        sys.stderr.write("\x1b[91mFatal Error: the licence key is not valid")  # no newline, as the real one
        sys.stderr.flush()
        time.sleep(600)
    if MODE == "hang":
        time.sleep(600)
    try:
        web = Server(("127.0.0.1", PORT), Http)
    except OSError:
        say("net", f"Could not bind on 127.0.0.1:{PORT} - is this address valid and not already in use?")
        sys.stderr.write("Fatal Error: could not bind")
        sys.stderr.flush()
        time.sleep(600)
    threading.Thread(target=web.serve_forever, daemon=True).start()
    udp = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    udp.bind(("127.0.0.1", PORT))
    for name in list(started):
        load(name)
    say("svadhesive", "Server license key authentication succeeded. Welcome!")
    for line in sys.stdin:
        command(line)


main()
