"""Starting, watching and stopping server programs.

A started server is owned by a small detached process, the keeper (keeper.py): it holds the console open, writes the log,
notices when the server is ready or has failed, takes commands on a loopback port that needs a token, and ends the server's
whole process tree when asked or when it dies itself. State: <server>/.fivemforge/server.json, log: server.log.
"""
from __future__ import annotations

import json
import os
import re
import secrets
import signal
import socket
import struct
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

from ..util import NO_WINDOW, PKG, ForgeError, run_proc, set_config
from . import artifacts, cfg, hidden, load_state, logs, quote, settings, startup, state_dir

WINDOWS = os.name == "nt"
KEY_PAGE = "https://portal.cfx.re/servers/registration-keys"
STAMP = re.compile(r"^\d\d:\d\d:\d\d\.\d{3} ")
# A start for a check listens on this PC only, and from its first moment: a program that listens on all addresses makes Windows ask the
# person about the firewall. On the command line it stands before every config file.
LOOPBACK = ("+endpoint_add_tcp", "127.0.0.1:0", "+endpoint_add_udp", "127.0.0.1:0")


# ---- processes ------------------------------------------------------------------------------------------------------------

def born(pid: int) -> int | None:
    """When this process was created, in system ticks; None when it is gone. Tells a reused pid from the original."""
    if not pid:
        return None
    if WINDOWS:
        import ctypes
        from ctypes import wintypes
        k = ctypes.WinDLL("kernel32", use_last_error=True)
        k.OpenProcess.restype = wintypes.HANDLE
        h = k.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
        if not h:
            return None
        try:
            t = [wintypes.FILETIME() for _ in range(4)]
            code = wintypes.DWORD()
            if not k.GetProcessTimes(wintypes.HANDLE(h), *(ctypes.byref(x) for x in t)) or not k.GetExitCodeProcess(
                wintypes.HANDLE(h), ctypes.byref(code)
            ):
                return None
            return (t[0].dwHighDateTime << 32 | t[0].dwLowDateTime) if code.value == 259 else None  # STILL_ACTIVE
        finally:
            k.CloseHandle(wintypes.HANDLE(h))
    if sys.platform == "darwin":
        return _born_on_a_mac(pid)
    try:
        stat = Path(f"/proc/{pid}/stat").read_text()
        fields = stat[stat.rindex(")") + 2 :].split()
        return None if fields[0] == "Z" else int(fields[19])
    except (OSError, ValueError, IndexError):
        return None


def _born_on_a_mac(pid: int) -> int | None:
    """macOS has no /proc; its libproc fills a struct proc_bsdinfo of 136 bytes: the state at 4, the start in seconds and microseconds at 120."""
    import ctypes
    try:
        ask = ctypes.CDLL("/usr/lib/libproc.dylib", use_errno=True).proc_pidinfo
    except (OSError, AttributeError):
        return None
    ask.argtypes = [ctypes.c_int, ctypes.c_int, ctypes.c_uint64, ctypes.c_void_p, ctypes.c_int]
    row = ctypes.create_string_buffer(136)
    if ask(pid, 3, 0, row, len(row)) != len(row) or struct.unpack_from("=I", row, 4)[0] == 5:  # PROC_PIDTBSDINFO; SZOMB: ended, not collected yet
        return None
    seconds, micro = struct.unpack_from("=QQ", row, 120)
    return seconds * 1_000_000 + micro


def kill_tree(pid: int, since: int | None) -> bool:
    """End a process and its children, but only if it is still the one that was started."""
    if born(pid) is None or since is None or born(pid) != since:
        return False
    if WINDOWS:
        run_proc(["taskkill", "/PID", pid, "/T", "/F"], timeout=30)
    else:
        try:
            mine, group = map(os.getpgid, (0, pid))
            if group == mine:       # not in a group of its own: the whole group would be this program and whoever called it
                os.kill(pid, 9)
            else:
                os.killpg(group, signal.SIGKILL)
        except OSError:
            return False
    return True


def tied(proc: subprocess.Popen):
    """Windows: a job object that ends the whole tree when it is closed, also when this process crashes."""
    import ctypes
    from ctypes import wintypes

    k = ctypes.WinDLL("kernel32", use_last_error=True)

    class Limits(ctypes.Structure):
        _fields_ = [
            ("a", ctypes.c_int64 * 2),
            ("flags", wintypes.DWORD),
            ("b", ctypes.c_size_t * 2),
            ("c", wintypes.DWORD),
            ("d", ctypes.c_size_t),
            ("e", wintypes.DWORD * 2),
            ("io", ctypes.c_uint64 * 6),
            ("mem", ctypes.c_size_t * 4),
        ]

    k.CreateJobObjectW.restype = wintypes.HANDLE
    job = wintypes.HANDLE(k.CreateJobObjectW(None, None))
    lim = Limits()
    lim.flags = 0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
    if not k.SetInformationJobObject(job, 9, ctypes.byref(lim), ctypes.sizeof(lim)) or not k.AssignProcessToJobObject(
        job, wintypes.HANDLE(int(proc._handle))
    ):
        k.CloseHandle(job)
        return None
    return lambda: k.CloseHandle(job)


class Child:
    """A program whose output is collected line by line from both streams, and whose tree can be ended for certain."""

    def __init__(self, argv, cwd: Path, console: bool, on_line=None, env: dict | None = None):
        self.lines: list[str] = []
        self.on_line = on_line
        self.last = self.started = time.time()
        self.lock = threading.Lock()
        try:
            if WINDOWS:
                self.proc = hidden.Program([str(a) for a in argv], cwd, env, console)
            else:
                self.proc = subprocess.Popen(
                    [str(a) for a in argv],
                    cwd=str(cwd),
                    env=env,
                    stdin=subprocess.PIPE if console else subprocess.DEVNULL,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    start_new_session=True,
                )
        except OSError as e:
            raise ForgeError(f"cannot run {argv[0]}: {e}", "install the server build again", next="fivemforge doctor") from e
        self.born = born(self.proc.pid)
        self._close = tied(self.proc) if WINDOWS else None
        self._open = [b"", b""]  # the unfinished last line of each stream
        self._readers = [threading.Thread(target=self._read, args=(i, s), daemon=True) for i, s in enumerate((self.proc.stdout, self.proc.stderr))]
        for t in self._readers:
            t.start()

    def _read(self, i: int, stream):
        with stream:
            while chunk := stream.read1(65536):
                with self.lock:
                    self.last = time.time()
                    *full, self._open[i] = (self._open[i] + chunk).split(b"\n")
                    for x in full:
                        self._add(x)
        self.settle(0)

    def _add(self, raw: bytes):
        line = logs.strip(raw.decode("utf-8", "replace")).removeprefix("cfx> ")
        self.lines.append(line)
        if self.on_line:
            self.on_line(line)

    def settle(self, quiet: float = 0.4) -> None:
        """Take a last line without a line end, such as the fatal message of Legacy, once the program has been quiet for a moment."""
        with self.lock:
            if time.time() - self.last >= quiet:
                for i, rest in enumerate(self._open):
                    self._open[i] = b""
                    if rest.strip() and rest.strip() != b"cfx>":
                        self._add(rest)

    def alive(self) -> bool:
        return self.proc.poll() is None

    def send(self, text: str) -> None:
        try:
            self.proc.stdin.write(text.encode("utf-8") + b"\n")
            self.proc.stdin.flush()
        except (OSError, ValueError) as e:
            raise ForgeError("the server's console is closed", "start the server again", next="fivemforge server start") from e

    def wait(self, seconds: float) -> bool:
        try:
            self.proc.wait(max(0.0, seconds))
            return True
        except subprocess.TimeoutExpired:
            return False

    def kill(self) -> None:
        if self._close:
            self._close()
            self._close = None
        if self.alive():
            if WINDOWS:
                kill_tree(self.proc.pid, self.born)
            else:
                try:
                    os.killpg(self.proc.pid, signal.SIGKILL)
                except OSError:
                    pass
        self.wait(10)
        for t in self._readers:
            t.join(3)


def run_until(argv, cwd: Path, pattern: re.Pattern, timeout: float, env: dict | None = None, up: tuple[str, float] | None = None) -> dict:
    """Run a program until it ends or prints a line that matches, let the rest of that output arrive, then end it.
    `up` is a text it prints once it runs, and the seconds it has from there: a slow start then costs patience, a hang does not.
    {lines, ended: exit|match|timeout, code, seconds}"""
    c = Child(argv, cwd, console=False, env=env)
    ended, hit = "timeout", 0.0
    try:
        until = c.started + timeout
        while time.time() < until:
            if not c.alive():
                ended = "exit"
                break
            c.settle()
            if up and any(up[0] in x for x in list(c.lines)):
                until, up = time.time() + up[1], None
            if not hit and any(pattern.search(x) for x in list(c.lines)):
                hit = time.time()
            if hit and (time.time() - c.last > 0.5 or time.time() - hit > 3):
                ended = "match"
                break
            time.sleep(0.05)
    finally:
        c.kill()
    return {"lines": list(c.lines), "ended": ended, "code": c.proc.returncode, "seconds": round(time.time() - c.started, 2)}


# ---- the server of a folder ---------------------------------------------------------------------------------------------------


def http_json(port: int, path: str, timeout: float = 2.0):
    """A JSON answer of the local server, or None."""
    try:
        with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(f"http://127.0.0.1:{port}/{path}", timeout=timeout) as r:
            return json.loads(r.read(5_000_000))
    except (OSError, ValueError, urllib.error.URLError):
        return None


def state(server: Path) -> dict:
    """What the keeper wrote, with `running` checked against the real process."""
    s = load_state(server, "server")
    s["running"] = bool(s) and s.get("phase") != "ended" and born(s.get("keeper", 0)) == s.get("keeper_born")
    return s


def ask(server: Path, op: str, timeout: float = 30, **values) -> dict:
    """One request to the keeper."""
    s = state(server)
    if not s["running"]:
        raise ForgeError("the server is not running", "start it first", next="fivemforge server start")
    try:
        with socket.create_connection(("127.0.0.1", s["control"]), timeout=5) as c:
            c.settimeout(timeout)
            c.sendall(json.dumps({"token": s["token"], "op": op, **values}).encode("utf-8") + b"\n")
            data = b""
            while chunk := c.recv(65536):
                data += chunk
        return json.loads(data)
    except (OSError, ValueError) as e:
        raise ForgeError(f"the server's keeper does not answer: {e}", "stop the server and start it again", next="fivemforge server stop") from e


def _busy(rows: dict) -> tuple[int, str, bool] | None:
    """The first endpoint port that cannot be had: port, tcp or udp, and whether Windows keeps it (WSAEACCES) or another program (WSAEADDRINUSE)."""
    for kind, typ in (("tcp", socket.SOCK_STREAM), ("udp", socket.SOCK_DGRAM)):
        for host, port in rows[kind]:
            fam = socket.AF_INET6 if ":" in host else socket.AF_INET
            with socket.socket(fam, typ) as s:
                if WINDOWS:
                    s.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
                elif typ == socket.SOCK_STREAM:     # connections of the server that just ended linger a minute; a listening program still counts
                    s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                try:
                    s.bind((host, port))
                except OSError as e:
                    return port, kind, getattr(e, "winerror", None) == 10013
    return None


def argv_for(edition: str, exe: Path, *more: str) -> list[str]:
    base = [str(exe)]
    if edition == "legacy" and exe.suffix == ".exe":  # run.sh sets it by itself on Linux
        base += ["+set", "citizen_dir", f"{exe.parent.as_posix()}/citizen/"]
    return [*base, *more, "+exec", "server.cfg"]


def need_key(server: Path, parsed: cfg.Cfg) -> None:
    key = cfg.licence(parsed)
    if key["state"] == "set":
        return
    where = f"{key['file']}, line {key['line']}" if key.get("file") else "secrets.cfg"
    raise ForgeError(
        "the server has no licence key; no FiveM server starts without one",
        f'a person creates a free key at {KEY_PAGE} and writes it into {where}: sv_licenseKey "cfxk_..."; never paste a key into a chat',
        next=f"fivemforge server scan {quote(server)}",
        file=str(server / (key.get("file") or "secrets.cfg")),
    )


def _listens(parsed: cfg.Cfg) -> str:
    return ", ".join(sorted({f"{h}:{p}" for rows in cfg.endpoints(parsed).values() for h, p in rows}))


def need_consent(server: Path, parsed: cfg.Cfg) -> None:
    """Only a person decides that others reach this PC."""
    if not cfg.is_public(parsed):
        return
    x = next((x for x in parsed.commands("endpoint_add_tcp", "endpoint_add_udp") if x.args and not cfg.is_local(x.args[0])), None)
    raise ForgeError(
        f"server.cfg opens this server to other computers: it listens on {_listens(parsed)}" + ("" if x else ", the default without endpoint lines"),
        "to test alone, write 127.0.0.1 into both endpoint_add lines; use --public only when the person wants others to join. "
        "Windows may then ask about its firewall, and the person answers",
        next="fivemforge guide server#start-and-drive-it",
        **({"at": f"{x.file}:{x.line}"} if x else {}),
    )


def start(server: Path, wait: float = 120, build: int | None = None, public: bool = False) -> dict:
    s = state(server)
    if s["running"]:
        return {**status(server), "note": "it was already running"}
    own = settings(server)
    parsed = cfg.parse(server)
    build, exe = artifacts.require(own["edition"], build or own.get("build"))
    if not public:
        need_consent(server, parsed)
    need_key(server, parsed)
    ends = cfg.endpoints(parsed)
    if held := _busy(ends):
        port, kind, reserved = held
        if reserved:
            raise ForgeError(f"Windows has reserved {kind} port {port}, no program may open it",
                             "another port in both endpoint_add lines of server.cfg. Hyper-V, WSL and Docker take blocks of ports, new ones after a "
                             f"restart of the PC: `netsh int ipv4 show excludedportrange {kind}` lists them", port=port)
        raise ForgeError(f"port {port} is in use by another program", "stop that program, or change both endpoint_add lines in server.cfg", port=port)
    folder = state_dir(server)
    (folder / "server.json").unlink(missing_ok=True)
    token = secrets.token_hex(16)
    launch = {
        "argv": argv_for(own["edition"], exe),
        "server": str(server),
        "token": token,
        "port": ends["tcp"][0][1],
        "edition": own["edition"],
        "build": build,
        "listens": _listens(parsed),
        "public": cfg.is_public(parsed),
    }
    flags = {"creationflags": NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP} if WINDOWS else {"start_new_session": True}
    env = dict(os.environ, PYTHONUTF8="1")
    # not -m: that looks for modules in its cwd first, and this one is a folder of the server
    code = f"import sys; sys.path = [{str(PKG.parent)!r}, *filter(None, sys.path)]; from fivemforge.server.keeper import main; main()"
    argv = [sys.executable, "-c", code]
    kw = {"cwd": str(folder), "env": env, "stdin": subprocess.PIPE, "stdout": subprocess.DEVNULL, "stderr": open(folder / "keeper.err", "wb")}
    with kw["stderr"]:
        try:  # outlive a host that ends its whole job when the command returns
            k = subprocess.Popen(argv, **kw, **({"creationflags": flags["creationflags"] | 0x01000000} if WINDOWS else flags))
        except OSError:
            k = subprocess.Popen(argv, **kw, **flags)
    k.stdin.write(json.dumps(launch).encode("utf-8"))
    k.stdin.close()
    set_config(server=str(server))
    t = time.time()
    while time.time() - t < wait:
        s = state(server)
        if s.get("phase") in ("ready", "failed", "ended"):
            break
        if k.poll() is not None and not s.get("phase"):
            raise ForgeError("the keeper process stopped", (folder / "keeper.err").read_text(encoding="utf-8", errors="replace")[-1500:], code=3)
        time.sleep(0.15)
    early = k.poll() is None and not s.get("phase")  # on a busy PC the keeper itself may need longer than the wait
    k.returncode = 0  # it goes on without us; keeps Popen from warning about a running child
    if s.get("phase") == "failed":
        stop(server, 0)
        return {**_summary(server, s), "ok": False}
    out = status(server)
    if out.get("phase") == "stopped" and not early:  # it was up for a moment, or never
        s = state(server)
        out = {**_summary(server, s), "phase": "ended", "ok": False, "next": f"fivemforge server logs {quote(server)}"}
        out.setdefault("reason", f"the server program ended by itself right after the start, exit code {s.get('code')}")
    elif s.get("phase") == "starting" or not s.get("phase"):
        out.update(ok=False, phase="starting", note=f"still starting after {wait:.0f} s; it keeps running", next="fivemforge server status")
    return out


def _summary(server: Path, s: dict) -> dict:
    found = logs.problems([x for x in read_log(server) if "resource category" not in x or not startup.only_empty(server, x)])
    out = {"phase": s.get("phase"), "server": str(server), "edition": s.get("edition"), "build": s.get("build")}
    if s.get("reason"):
        out["reason"] = s["reason"]
        out.update({k: v for k, v in logs.explain(s["reason"]).items() if k != "guide"})
    if found["items"]:
        out["problems"] = found
    return out


def status(server: Path) -> dict:
    s = state(server)
    if not s["running"]:
        out = _summary(server, {**s, "phase": "stopped"}) if s.get("log") else {"phase": "stopped", "server": str(server)}
        if s.get("phase") not in ("ended", None) and s.get("child"):  # the keeper died
            kill_tree(s["child"], s.get("child_born"))
        return {**out, "ok": True, "next": f"fivemforge server start {quote(server)}"}
    out = _summary(server, s)
    out.update(pid=s["child"], port=s["port"], up_seconds=round(time.time() - s["since"]))
    if s.get("listens"):
        out["listens_on"] = f"{s['listens']}, " + ("open to other computers" if s["public"] else "this PC only")
    if s["phase"] == "ready":
        dyn, info = http_json(s["port"], "dynamic.json"), http_json(s["port"], "info.json")
        if dyn:
            out["players"] = f"{dyn.get('clients', '?')} of {dyn.get('sv_maxclients', '?')}"
        if info:
            out["resources_started"] = len(info.get("resources") or [])
            out["version"] = info.get("server")
    out["ok"] = not (out.get("problems") or {}).get("errors")
    return out


def stop(server: Path, timeout: float = 10) -> dict:
    s = state(server)
    if not s["running"]:
        left = bool(s.get("child")) and s.get("phase") != "ended" and kill_tree(s["child"], s.get("child_born"))
        return {"stopped": left, "note": "ended a server whose keeper was gone" if left else "it was not running"}
    r = ask(server, "stop", timeout=timeout + 30, seconds=timeout)
    t = time.time()
    while born(s["keeper"]) == s["keeper_born"] and time.time() - t < 5:  # it still holds the log for a moment after the server is gone
        time.sleep(0.05)
    return {"stopped": True, "how": r.get("how")}


def run(server: Path, command: str, wait: float = 5) -> dict:
    """A console command and what the server printed after it."""
    if re.match(r"\s*(quit|exit)\b", command):
        return stop(server)
    if re.search(r"(?i)sv_licen[cs]ekey", command):
        raise ForgeError("the licence key belongs in secrets.cfg, not in a command", "a person writes it there", next="fivemforge guide server")
    r = ask(server, "run", timeout=wait + 15, command=command, seconds=wait)
    out = {"command": command, "output": r["lines"][-60:]}
    if len(r["lines"]) > 60:
        out["cut"] = f"{len(r['lines']) - 60} earlier lines: fivemforge server logs --tail 200"
    found = logs.problems(r["lines"])
    if found["items"]:
        out["problems"] = found
        out["ok"] = not found["errors"]
    if not r["lines"]:
        out["note"] = "the server printed nothing; Legacy also stays silent for a command it does not know"
    return out


def read_log(server: Path, since: float = 0) -> list[str]:
    """The lines of the last start; with `since` those of the last so many seconds."""
    p = server / ".fivemforge" / "server.log"
    lines = p.read_text(encoding="utf-8", errors="replace").splitlines() if p.is_file() else []
    if since:
        lines = _late(lines, since)
    return [STAMP.sub("", x) for x in lines]


def _late(lines: list[str], since: float) -> list[str]:
    """From the end backwards: the clock in front of a line has no date, so every step back over midnight is a day."""
    now = time.localtime()
    clock, gone = now.tm_hour * 3600 + now.tm_min * 60 + now.tm_sec, 0.0
    for i in range(len(lines) - 1, -1, -1):
        if not STAMP.match(lines[i]):
            continue
        h, m, s = lines[i][:8].split(":")
        at = int(h) * 3600 + int(m) * 60 + int(s)
        step = (clock - at) % 86400
        gone += step if step < 86390 else 0     # a line of this second, written a moment after `now`
        clock = at
        if gone > since:
            return lines[i + 1:]
    return lines
