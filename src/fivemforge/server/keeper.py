"""The process that owns one running server. Started by process.start(), told what to run as JSON on stdin.

Phases: starting -> ready -> ended, or starting -> failed (a fatal line; the program may still be open) -> ended.
"""
from __future__ import annotations

import hmac
import json
import os
import socket
import sys
import threading
import time
from pathlib import Path

from ..util import save_json
from . import logs
from .process import Child, born, http_json

KEEP = 20_000_000  # bytes of the log before it starts over


class Keeper:
    def __init__(self, launch: dict):
        self.server = Path(launch["server"])
        self.folder = self.server / ".fivemforge"
        log = self.folder / "server.log"
        if log.is_file():
            os.replace(log, self.folder / "server.previous.log")
        self.log = open(log, "a", encoding="utf-8", newline="\n")
        self.token = launch["token"]
        self.door = socket.create_server(("127.0.0.1", 0))
        self.lock = threading.Lock()
        self.child = Child(launch["argv"], self.server, console=True, on_line=self.line)
        self.state = {
            "phase": "starting",
            "keeper": os.getpid(),
            "keeper_born": born(os.getpid()),
            "child": self.child.proc.pid,
            "child_born": self.child.born,
            "control": self.door.getsockname()[1],
            "token": self.token,
            "port": launch["port"],
            "edition": launch["edition"],
            "build": launch["build"],
            "listens": launch["listens"],
            "public": launch["public"],
            "since": time.time(),
            "log": str(log),
        }
        self.write()

    def write(self, **values):
        with self.lock:
            self.state.update(values)
            save_json(self.folder / "server.json", self.state)

    def line(self, text: str):
        now = time.time()
        if self.log.tell() > KEEP:
            self.log.truncate(0)
        self.log.write(f"{time.strftime('%H:%M:%S', time.localtime(now))}.{int(now * 1000) % 1000:03d} {text}\n")
        self.log.flush()

    def watch(self):
        """Moves the phase on until the server has ended."""
        c, seen, answered = self.child, 0, 0.0
        while c.alive():
            c.settle()
            if self.state["phase"] == "starting":
                new = c.lines[seen:]
                seen += len(new)
                fatal = next((x for x in new if logs.FATAL.search(x)), None)
                if fatal:
                    time.sleep(0.4)
                    self.write(phase="failed", reason=logs.parse(fatal)["text"])
                elif answered or http_json(self.state["port"], "dynamic.json"):
                    answered = answered or time.time()
                    if time.time() - c.last > 1 or time.time() - answered > 15:  # the resources have stopped talking
                        self.write(phase="ready", ready_after=round(time.time() - self.state["since"], 1))
            elif any(x.startswith("Fatal Error: ") for x in c.lines[-20:]):  # it waits in a message box, on a desktop nobody sees
                c.kill()
            time.sleep(0.5 if self.state["phase"] == "starting" else 0.2)
        fatal = next((x for x in c.lines if logs.FATAL.search(x)), None)
        reason = self.state.get("reason") or (logs.parse(fatal)["text"] if fatal else "")
        self.write(phase="ended", code=c.proc.returncode, ended=time.time(), **({"reason": reason} if reason else {}))

    def serve(self):
        while True:
            try:
                conn, _ = self.door.accept()
            except OSError:
                return
            threading.Thread(target=self.answer, args=(conn,), daemon=True).start()

    def answer(self, conn: socket.socket):
        with conn:
            try:
                conn.settimeout(5)
                data = b""
                while not data.endswith(b"\n") and len(data) < 100_000:
                    chunk = conn.recv(65536)
                    if not chunk:
                        return
                    data += chunk
                req = json.loads(data)
                if not isinstance(req, dict) or not hmac.compare_digest(str(req.get("token", "")), self.token):
                    return
                conn.settimeout(None)
                conn.sendall(json.dumps(self.do(req)).encode("utf-8"))
            except (OSError, ValueError):
                return

    def do(self, req: dict) -> dict:
        c = self.child
        if req["op"] == "stop":
            how = self.stop(float(req.get("seconds", 10)))
            return {"how": how}
        start, limit = len(c.lines), float(req.get("seconds", 5))
        c.send(req["command"])
        t = time.time()
        while time.time() - t < limit:  # done when the server has been quiet for a moment
            time.sleep(0.05)
            quiet = time.time() - max(c.last, t)
            if not c.alive() or quiet > (0.6 if len(c.lines) > start else 1.5):
                break
        return {"lines": [x for x in c.lines[start:] if x.strip()]}

    def stop(self, seconds: float) -> str:
        c = self.child
        try:
            c.send("quit")
            if seconds and c.wait(seconds):
                return "quit"
            c.proc.stdin.close()
            if seconds and c.wait(2):
                return "quit, console closed"
        except Exception:  # noqa: BLE001 - a closed console; ending the process is what counts
            pass
        c.kill()
        return "ended the process, it did not react to quit"


def main() -> None:
    k = Keeper(json.loads(sys.stdin.buffer.read()))
    try:
        threading.Thread(target=k.serve, daemon=True).start()
        k.watch()
        time.sleep(0.3)  # let the answer to `stop` leave
    finally:
        k.child.kill()
        k.log.close()


if __name__ == "__main__":
    main()
