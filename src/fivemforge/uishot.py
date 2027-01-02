"""A real Chromium driven over the DevTools protocol with the standard library, for `fivemforge ui`.

    with uishot.Browser() as b:                      # headless, a temporary profile, no network
        tab = b.tab(1920, 1080, answer)              # answer(request) -> Reply | None (None: let it through)
        tab.goto("https://nui-game-internal/ui/root.html")
        tab.eval("document.title")                   # JSON-able value; frame="name" evaluates inside that iframe
        png = tab.shot()

Two pinned builds have the Chromium versions the clients ship: 144 for FiveM on GTA V Legacy, 103 for GTA V Enhanced. A CSS or
JavaScript feature that is too new fails here as it does in the game. An installed Edge or Chrome works too and is reported as
newer. Only our own process is ever closed.
"""

from __future__ import annotations

import base64
import contextlib
import json
import os
import re
import select
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from .util import NO_WINDOW, ForgeError, config, download, extract, home, on_path, tools_dir

# The clients' own: vendor/cef/cef_build_name.txt in citizenfx/fivem says 144.0.7559.264, Enhanced ships products/libcef/v103 (103.0.5060.134).
CLIENT_CHROMIUM = {"legacy": 144, "enhanced": 103}
TESTING = "https://storage.googleapis.com/chrome-for-testing-public/144.0.7559.133"
SNAPSHOT = "https://commondatastorage.googleapis.com/chromium-browser-snapshots"  # the last builds before 103 was branched at 1002911


@dataclass(frozen=True)
class Build:
    version: str
    folder: str  # below .forge/tools
    setup: str
    files: dict  # sys.platform: (URL, SHA-256, program)


BUILDS = {
    "legacy": Build(
        "144.0.7559.133",
        "browser",
        "fivemforge setup browser",
        {
            "win32": (
                f"{TESTING}/win64/chrome-headless-shell-win64.zip",
                "f023c7843d011727cee50d12b32902e7fc1c1672b1fbd41adb17bfdd95eb32b9",
                "chrome-headless-shell.exe",
            ),
            "linux": (
                f"{TESTING}/linux64/chrome-headless-shell-linux64.zip",
                "b0c120c9c3989823656f75514721d6715590524747e26feeacc18d34ef78225e",
                "chrome-headless-shell",
            ),
        },
    ),
    "enhanced": Build(
        "103.0.5060.0",
        "browser-enhanced",
        "fivemforge setup browser-enhanced",
        {
            "win32": (f"{SNAPSHOT}/Win_x64/1002885/chrome-win.zip", "418f1989199b16fc7547af0dd1b89e563996eec4158557083b0b4657d79a9154", "chrome.exe"),
            "linux": (
                f"{SNAPSHOT}/Linux_x64/1002910/headless-shell.zip",
                "008e912be6f9a74a9adde76d2258dd6f176e9bafd3d95e2c9ccaf50d2fdf304f",
                "headless_shell",
            ),
        },
    ),
}
SETUP = BUILDS["legacy"].setup
START = 90  # seconds a browser may take to open its port; a PC that renders or copies needs more than half a minute

FLAGS = [
    "--remote-debugging-port=0",
    "--no-first-run",
    "--no-default-browser-check",
    "--mute-audio",
    "--force-device-scale-factor=1",
    "--force-color-profile=srgb",
    "--autoplay-policy=no-user-gesture-required",
    "--disable-extensions",
    "--disable-sync",
    "--disable-background-networking",
    "--disable-component-update",
    "--disable-default-apps",
    "--disable-client-side-phishing-detection",
    # One process per tab: the resource's iframe stays reachable from the tab's own session.
    "--disable-site-isolation-trials",
    "--disable-features=IsolateOrigins,site-per-process,Translate,MediaRouter,OptimizationHints,HardwareMediaKeyHandling,PrintCompositor,"
    "WebUSB,WebBluetooth,WebHID,SerialAPI,Spellcheck,LiveCaption,ComputePressure,msEdgeSidebarV2,CalculateNativeWinOcclusion",
    "--disable-blink-features=WidthAndHeightAsPresentationAttributesOnNestedSvg,SelectionAndFocusedVisiblePositionMatch,SpellcheckAPI,DocumentPictureInPictureAPI,BlockingFocusWithoutUserActivation",  # the last: a framed page takes the keyboard by itself, as in the client
]


# ---- which browser ----------------------------------------------------------------------------------------------------


def own(edition: str) -> Path | None:
    """The pinned build of this edition, when it is installed."""
    build = BUILDS[edition]
    if sys.platform not in build.files:
        return None
    exe = tools_dir() / build.folder / build.files[sys.platform][2]
    return exe if exe.is_file() else None


def installed() -> list[Path]:
    """Browsers of the system that speak the DevTools protocol."""
    out: list[Path] = []
    if os.name == "nt":
        roots = [os.environ.get(k) for k in ("ProgramFiles(x86)", "ProgramFiles", "LOCALAPPDATA")]
        for tail in ("Microsoft/Edge/Application/msedge.exe", "Google/Chrome/Application/chrome.exe", "Chromium/Application/chrome.exe"):
            out += [Path(r) / tail for r in roots if r]
    elif sys.platform == "darwin":
        out += [
            Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"),
            Path("/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge"),
        ]
    else:
        out += [Path(p) for n in ("google-chrome", "chromium", "chromium-browser", "microsoft-edge") if (p := on_path(n))]
    return [p for p in out if p.is_file()]


def find(prefer: str | None = None, edition: str = "legacy") -> Path:
    """An explicit path, config tools.browser, the pinned build of this edition, the other one, then what the system has."""
    named = prefer or (config().get("tools") or {}).get("browser")
    if named:
        if Path(named).is_file():
            return Path(named)
        raise ForgeError(f"no browser at {named}", "give the path of msedge.exe, chrome.exe or chrome-headless-shell", next=SETUP)
    mine = own(edition) or own("legacy")
    if mine:
        return mine
    found = installed()
    if not found:
        raise ForgeError("no Chromium browser found", f"{SETUP} downloads a headless one (110 MB), or install Edge or Chrome", next=SETUP)
    return found[0]


def probe(edition: str) -> dict:
    build, mine = BUILDS[edition], own(edition)
    if mine:
        return {"ready": True, "version": build.version, "path": str(mine)}
    found = installed()
    if found and edition == "legacy":
        return {
            "ready": True,
            "version": f"{found[0].stem} of this system, newer than the client's Chromium {CLIENT_CHROMIUM[edition]}",
            "path": str(found[0]),
            "fix": build.setup,
        }
    return {"ready": False, "fix": build.setup}


def install(edition: str) -> dict:
    build = BUILDS[edition]
    if sys.platform not in build.files:
        raise ForgeError(f"no pinned browser for {sys.platform}", "install Edge or Chrome; the ui command uses it")
    url, sha, program = build.files[sys.platform]
    arc = home() / "cache" / f"{build.version}-{url.rsplit('/', 1)[1]}"
    download(url, arc, sha)
    dest = tools_dir() / build.folder
    if dest.exists():
        shutil.rmtree(dest)
    extract(arc, dest, strip=1)
    arc.unlink()
    (dest / "interactive_ui_tests.exe").unlink(missing_ok=True)  # 130 MB of Chromium's own tests in the snapshot
    if os.name != "nt":
        (dest / program).chmod(0o755)
    return {"path": str(dest / program), "version": build.version}


# ---- the wire -----------------------------------------------------------------------------------------------------------


class Socket:
    """The client side of RFC 6455, as much as the DevTools endpoint uses."""

    def __init__(self, port: int, path: str):
        self.sock = socket.create_connection(("127.0.0.1", port), 10)
        key = base64.b64encode(os.urandom(16)).decode()
        self.sock.sendall(
            (
                f"GET {path} HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                f"Sec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n"
            ).encode()
        )
        self.buf = bytearray()
        while b"\r\n\r\n" not in self.buf:
            self._fill(10)
        head, _, rest = bytes(self.buf).partition(b"\r\n\r\n")
        if b" 101 " not in head.split(b"\r\n")[0]:
            raise ForgeError(f"the browser refused the DevTools connection: {head[:120]!r}", "run the command again")
        self.buf = bytearray(rest)
        self.parts = bytearray()

    def _fill(self, timeout: float) -> bool:
        if not select.select([self.sock], [], [], max(0.0, timeout))[0]:
            return False
        data = self.sock.recv(1 << 20)
        if not data:
            raise ConnectionError("the browser closed the connection")
        self.buf += data
        return True

    def send(self, text: str) -> None:
        self._frame(1, text.encode("utf-8"))

    def _frame(self, op: int, data: bytes) -> None:
        n, mask = len(data), os.urandom(4)
        head = bytes([0x80 | op]) + (
            bytes([0x80 | n]) if n < 126 else b"\xfe" + n.to_bytes(2, "big") if n < 65536 else b"\xff" + n.to_bytes(8, "big")
        )
        key = (mask * (n // 4 + 1))[:n]
        body = (int.from_bytes(data, "little") ^ int.from_bytes(key, "little")).to_bytes(n, "little")
        self.sock.settimeout(60)
        self.sock.sendall(head + mask + body)

    def recv(self, timeout: float) -> str | None:
        """The next text message, or None when nothing arrived in time."""
        end = time.monotonic() + timeout
        while True:
            frame = self._take()
            if frame:
                fin, op, data = frame
                if op == 8:
                    raise ConnectionError("the browser closed the connection")
                if op == 9:
                    self._frame(10, data)
                elif op in (0, 1, 2):
                    self.parts += data
                    if fin:
                        text = self.parts.decode("utf-8", "replace")
                        self.parts = bytearray()
                        return text
                continue
            if not self._fill(end - time.monotonic()) and time.monotonic() >= end:
                return None

    def _take(self) -> tuple[bool, int, bytes] | None:
        b = self.buf
        if len(b) < 2:
            return None
        n, at = b[1] & 0x7F, 2
        if n == 126:
            n, at = int.from_bytes(b[2:4], "big"), 4
        elif n == 127:
            n, at = int.from_bytes(b[2:10], "big"), 10
        if len(b) < at or len(b) < at + n:
            return None
        frame = bool(b[0] & 0x80), b[0] & 0x0F, bytes(b[at : at + n])
        del b[: at + n]
        return frame

    def close(self) -> None:
        self.sock.close()


class Silent(ForgeError):
    """The browser did not answer in time. On a busy PC a new one often does, so the caller may try once more."""


class Wire:
    """One DevTools connection: calls, events by (session, method), and timers. Everything runs in the caller's thread."""

    def __init__(self, port: int, path: str):
        self.sock, self.last, self.replies, self.on, self.timers = Socket(port, path), 0, {}, {}, []

    def post(self, method: str, params: dict | None = None, session: str | None = None, keep: bool = False) -> int:
        """Send without waiting; the answer is dropped unless `keep`."""
        self.last += 1
        if keep:
            self.replies[self.last] = None
        self.sock.send(json.dumps({"id": self.last, "method": method, "params": params or {}, **({"sessionId": session} if session else {})}))
        return self.last

    def call(self, method: str, params: dict | None = None, session: str | None = None, timeout: float = 40) -> dict:
        i, end = self.post(method, params, session, keep=True), time.monotonic() + timeout
        while self.replies[i] is None:
            if time.monotonic() > end:
                self.replies.pop(i)
                raise Silent(
                    f"the page did not answer {method} within {timeout:.0f} s", "a script that never yields blocks every NUI page in the game too"
                )
            self.pump(0.25)
        r = self.replies.pop(i)
        if "error" in r:
            raise RuntimeError(f"{method}: {r['error'].get('message')}")
        return r.get("result") or {}

    def pump(self, seconds: float) -> None:
        """Handle one message, or let the time pass; due timers run first."""
        now = time.monotonic()
        for t in [t for t in self.timers if t[0] <= now]:
            self.timers.remove(t)
            t[1]()
        wait = min([seconds, *[max(0.0, t[0] - time.monotonic()) for t in self.timers]])
        raw = self.sock.recv(wait)
        if raw is None:
            return
        m = json.loads(raw)
        if "id" in m:
            if m["id"] in self.replies:
                self.replies[m["id"]] = m
            return
        fn = self.on.get((m.get("sessionId"), m.get("method")))
        if fn:
            fn(m.get("params") or {})

    def later(self, seconds: float, fn: Callable) -> None:
        self.timers.append((time.monotonic() + seconds, fn))


def start(exe: str | None = None, online: bool = False, edition: str = "legacy") -> "Browser":
    """A browser that answers; the second try is for a PC that was busy during the first."""
    try:
        return Browser(exe, online, edition)
    except Silent:
        return Browser(exe, online, edition)


class Browser:
    """The browser process. `tab` may be called from several threads: every tab has a connection of its own."""

    def __init__(self, exe: str | None = None, online: bool = False, edition: str = "legacy"):
        self.exe = find(exe, edition).resolve()     # started through a linked folder, Chromium 103 loses its pages
        for old in Path(tempfile.gettempdir()).glob("forge-ui-*"):  # on a busy PC a child process may hold its profile until after close()
            with contextlib.suppress(OSError):
                if time.time() - old.stat().st_mtime > 3600:
                    shutil.rmtree(old, ignore_errors=True)
        self.profile = Path(tempfile.mkdtemp(prefix="forge-ui-"))
        shell = "headless" in self.exe.name
        argv = [str(self.exe), "--headless" if shell else "--headless=new", *FLAGS, f"--user-data-dir={self.profile}"]
        if not online:
            argv.append("--host-resolver-rules=MAP * ~NOTFOUND")
        if os.name != "nt" and hasattr(os, "geteuid") and os.geteuid() == 0:
            argv.append("--no-sandbox")
        try:
            self.proc = subprocess.Popen(
                [*argv, "about:blank"], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=NO_WINDOW
            )
        except OSError as e:
            shutil.rmtree(self.profile, ignore_errors=True)
            raise ForgeError(f"cannot start {self.exe.name}: {e}", SETUP, next=SETUP) from e
        self.wire = self._tie = None
        if os.name == "nt":     # a run that is stopped from outside takes its browser along instead of leaving it in the background
            from .server.process import tied

            self._tie = tied(self.proc)
        try:
            self.port, self.path = self._port()
            self.wire = Wire(self.port, self.path)
            self.version = self.wire.call("Browser.getVersion")["product"]
        except BaseException:
            self.close()
            raise

    @property
    def major(self) -> int:
        m = re.search(r"/(\d+)", self.version)
        return int(m[1]) if m else 0

    def _port(self) -> tuple[int, str]:
        f, end = self.profile / "DevToolsActivePort", time.monotonic() + START
        while time.monotonic() < end:
            if self.proc.poll() is not None:
                break
            try:
                lines = f.read_text(encoding="ascii").split()
                if len(lines) == 2:
                    return int(lines[0]), lines[1]
            except (OSError, ValueError):
                pass
            time.sleep(0.05)
        if self.proc.poll() is None:  # alive, only slow: another browser would not start faster
            raise Silent(f"{self.exe.name} did not start in {START} seconds", "the PC is busy: close what else runs, then run it again")
        raise Silent(f"{self.exe.name} did not start headless", f"{SETUP} installs a browser made for this", next=SETUP)

    def tab(self, width: int, height: int, answer: Callable) -> "Tab":
        return Tab(self, width, height, answer)

    def close(self) -> None:
        try:        # it has nothing to save, and asked politely it takes three times as long; its child processes end with it
            self.proc.kill()
            self.proc.wait(20)
        except (OSError, subprocess.TimeoutExpired):
            pass    # a busy PC: the pictures are done, do not fail for this
        finally:
            if self._tie:
                self._tie()
            if self.wire:
                self.wire.sock.close()
            for _ in range(20):  # the last child may still hold a profile file for a moment
                shutil.rmtree(self.profile, ignore_errors=True)
                if not self.profile.exists():
                    break
                time.sleep(0.1)

    def __enter__(self) -> "Browser":
        return self

    def __exit__(self, *_) -> None:
        self.close()


# ---- a tab --------------------------------------------------------------------------------------------------------------


@dataclass
class Reply:
    status: int = 200
    body: bytes = b""
    type: str = "application/json"
    after: float = 0.0  # seconds until it is sent; negative: held until Tab.release
    headers: dict = field(default_factory=dict)
    request: str = ""  # set while it is held


KEYS = {
    "Escape": 27,
    "Enter": 13,
    "Tab": 9,
    "Backspace": 8,
    "Delete": 46,
    "Space": 32,
    "ArrowLeft": 37,
    "ArrowUp": 38,
    "ArrowRight": 39,
    "ArrowDown": 40,
    "Home": 36,
    "End": 35,
    "PageUp": 33,
    "PageDown": 34,
    **{f"F{i}": 111 + i for i in range(1, 13)},
}


class Tab:
    """A tab in a context of its own (empty storage). Frames are addressed by their name."""

    def __init__(self, browser: Browser, width: int, height: int, answer: Callable):
        self.browser, self.width, self.height, self.answer = browser, width, height, answer
        self.wire = Wire(browser.port, browser.path)
        self.context = self.wire.call("Target.createBrowserContext")["browserContextId"]
        self.target = self.wire.call(
            "Target.createTarget", {"url": "about:blank", "browserContextId": self.context, "width": width, "height": height}
        )["targetId"]
        self.session = self.wire.call("Target.attachToTarget", {"targetId": self.target, "flatten": True})["sessionId"]
        self.frames: dict[str, str] = {}  # frame id -> name
        self.contexts: dict[str, int] = {}  # frame id -> execution context
        self.console: list[dict] = []
        self.mouse = (0.0, 0.0)
        for event, fn in {
            "Runtime.executionContextCreated": self._context,
            "Runtime.executionContextsCleared": lambda _: self.contexts.clear(),
            "Page.frameNavigated": self._navigated,
            "Page.frameDetached": lambda p: self.frames.pop(p["frameId"], None),
            "Runtime.consoleAPICalled": self._console,
            "Runtime.exceptionThrown": self._exception,
            "Log.entryAdded": self._log,
            "Fetch.requestPaused": self._request,
        }.items():
            self.wire.on[(self.session, event)] = fn
        self.call("Emulation.setDeviceMetricsOverride", {"width": width, "height": height, "deviceScaleFactor": 1, "mobile": False})
        for domain in ("Page", "Runtime", "Log", "Performance"):
            self.call(f"{domain}.enable")
        self.call("Fetch.enable", {"patterns": [{"urlPattern": "http*"}]})
        self.call("Emulation.setFocusEmulationEnabled", {"enabled": True})

    def call(self, method: str, params: dict | None = None, timeout: float = 40) -> dict:
        return self.wire.call(method, params, self.session, timeout)

    # events
    def _context(self, p: dict) -> None:
        aux = p["context"].get("auxData") or {}
        if aux.get("isDefault"):
            self.contexts[aux["frameId"]] = p["context"]["id"]

    def _navigated(self, p: dict) -> None:
        self.frames[p["frame"]["id"]] = p["frame"].get("name") or ""

    def _console(self, p: dict) -> None:
        text = " ".join(str(a.get("value", a.get("description", a.get("type")))) for a in p.get("args", []))
        at = ((p.get("stackTrace") or {}).get("callFrames") or [{}])[0]
        self.console.append(
            {
                "level": {"warning": "warning", "error": "error", "assert": "error"}.get(p["type"], "log"),
                "text": text,
                "url": at.get("url", ""),
                "line": at.get("lineNumber", -1) + 1,
            }
        )

    def _exception(self, p: dict) -> None:
        d = p["exceptionDetails"]
        text = (d.get("exception") or {}).get("description") or d.get("text", "")
        self.console.append({"level": "error", "text": text, "url": d.get("url", ""), "line": d.get("lineNumber", -1) + 1, "thrown": True})

    def _log(self, p: dict) -> None:
        e = p["entry"]
        if e.get("source") != "network":  # failed requests are recorded where they are answered
            self.console.append(
                {
                    "level": e["level"] if e["level"] in ("error", "warning") else "log",
                    "text": e["text"],
                    "url": e.get("url", ""),
                    "line": e.get("lineNumber", 0),
                }
            )

    def _request(self, p: dict) -> None:
        rid, r = p["requestId"], self.answer({**p["request"], "type": p.get("resourceType", "")})
        if r is None:
            self.wire.post("Fetch.continueRequest", {"requestId": rid}, self.session)
        elif r.after < 0:
            r.request = rid
        elif r.after:
            self.wire.later(r.after, lambda: self._fulfil(rid, r))
        else:
            self._fulfil(rid, r)

    def release(self, held: Reply, answer: Reply) -> None:
        if answer.after >= 0:
            self._fulfil(held.request, answer)

    def _fulfil(self, rid: str, r: Reply) -> None:
        head = {
            "content-type": r.type,
            "access-control-allow-origin": "*",
            "access-control-allow-methods": "POST, GET, OPTIONS",
            "access-control-allow-headers": "*",
            "cache-control": "no-cache, must-revalidate",
            **r.headers,
        }
        self.wire.post(
            "Fetch.fulfillRequest",
            {
                "requestId": rid,
                "responseCode": r.status,
                "body": base64.b64encode(r.body).decode(),
                "responseHeaders": [{"name": k, "value": v} for k, v in head.items()],
            },
            self.session,
        )

    # actions
    def goto(self, url: str, timeout: float = 30) -> None:
        err = self.call("Page.navigate", {"url": url}).get("errorText")
        if err:
            raise ForgeError(f"cannot open {url}: {err}", "check ui_page in the manifest")
        self.until(lambda: self.eval("document.readyState") == "complete", timeout)

    def before(self, script: str) -> None:
        """Run a script in every new document before the page's own scripts."""
        self.call("Page.addScriptToEvaluateOnNewDocument", {"source": script})

    def frame(self, name: str) -> int | None:
        fid = next((f for f, n in self.frames.items() if n == name), None)
        return self.contexts.get(fid) if fid else None

    def eval(self, code: str, frame: str | None = None, timeout: float = 40):
        params = {"expression": code, "returnByValue": True, "awaitPromise": True, "userGesture": True}
        if frame is not None:
            ctx = self.frame(frame)
            if ctx is None:
                raise ForgeError(f"the page of {frame} is not loaded", "it navigated away or failed to load; see `requests`")
            params["contextId"] = ctx
        r = self.call("Runtime.evaluate", params, timeout)
        if "exceptionDetails" in r:
            d = r["exceptionDetails"]
            raise RuntimeError(((d.get("exception") or {}).get("description") or d.get("text", "")).split("\n")[0])
        return r["result"].get("value")

    def sleep(self, seconds: float, tick: Callable | None = None) -> None:
        end = time.monotonic() + seconds
        while (left := end - time.monotonic()) > 0:
            self.wire.pump(min(left, 0.05))
            if tick:
                tick()

    def until(self, test: Callable, timeout: float, tick: Callable | None = None):
        """Poll until test() is truthy; returns its last value."""
        end = time.monotonic() + timeout
        while True:
            v = test()
            if v or time.monotonic() > end:
                return v
            self.sleep(0.05, tick)

    def move(self, x: float, y: float, down: bool = False) -> None:
        self.mouse = (x, y)
        self.call("Input.dispatchMouseEvent", {"type": "mouseMoved", "x": x, "y": y, **({"button": "left", "buttons": 1} if down else {})})

    def button(self, kind: str, count: int = 1, which: str = "left") -> None:
        x, y = self.mouse
        held = {"left": 1, "right": 2}[which] if kind == "mousePressed" else 0
        self.call("Input.dispatchMouseEvent", {"type": kind, "x": x, "y": y, "button": which, "buttons": held, "clickCount": count})

    def click(self, x: float, y: float, which: str = "left") -> None:
        self.move(x, y)
        self.button("mousePressed", which=which)
        self.button("mouseReleased", which=which)

    def touch(self, x: float, y: float) -> None:
        self.call("Emulation.setTouchEmulationEnabled", {"enabled": True})
        self.call("Input.dispatchTouchEvent", {"type": "touchStart", "touchPoints": [{"x": x, "y": y}]})
        self.call("Input.dispatchTouchEvent", {"type": "touchEnd", "touchPoints": []})
        self.call("Emulation.setTouchEmulationEnabled", {"enabled": False})

    def drag(self, x: float, y: float, dx: float, dy: float, steps: int = 8) -> None:
        self.move(x, y)
        self.button("mousePressed")
        for i in range(1, steps + 1):
            self.move(x + dx * i / steps, y + dy * i / steps, down=True)
        self.button("mouseReleased")

    def wheel(self, x: float, y: float, dy: float) -> None:
        self.call("Input.dispatchMouseEvent", {"type": "mouseWheel", "x": x, "y": y, "deltaX": 0, "deltaY": dy})

    def key(self, name: str, only: str | None = None) -> None:
        """A key by its KeyboardEvent.key name (Escape, ArrowDown, a, 1), with Shift+ or Control+ in front when needed.
        `only` "down" or "up": half of the stroke."""
        *mods, key = name.split("+") if len(name) > 1 else [name]
        bits = sum({"Alt": 1, "Control": 2, "Ctrl": 2, "Shift": 8}.get(m, 0) for m in mods)
        if key not in KEYS and len(key) != 1:
            raise ForgeError(f"unknown key {name!r}", f"use a character or one of {', '.join(k for k in KEYS if not k.startswith('F'))}, F1 to F12")
        text = {"Enter": "\r", "Space": " "}.get(key, key if len(key) == 1 else "")
        code = KEYS.get(key) or ord(key.upper())
        p = {
            "key": " " if key == "Space" else key,
            "code": key if key in KEYS else f"Key{key.upper()}" if key.isalpha() else f"Digit{key}" if key.isdigit() else "",
            "windowsVirtualKeyCode": code,
            "modifiers": bits,
        }
        if only != "up":
            self.call(
                "Input.dispatchKeyEvent",
                {"type": "keyDown" if text and not bits & 3 else "rawKeyDown", **p, **({"text": text} if text and not bits & 3 else {})},
            )
        if only != "down":
            self.call("Input.dispatchKeyEvent", {"type": "keyUp", **p})

    def type(self, text: str) -> None:
        for ch in text:
            self.key("Enter" if ch == "\n" else "Space" if ch == " " else ch) if ch.isascii() and (ch.isalnum() or ch in " \n") else self.call(
                "Input.insertText", {"text": ch}
            )

    def shot(self, clip: dict | None = None) -> bytes:
        r = self.call(
            "Page.captureScreenshot", {"format": "png", "optimizeForSpeed": True, **({"clip": {**clip, "scale": 1}} if clip else {})}, timeout=60
        )
        return base64.b64decode(r["data"])

    def trace(self, seconds: float, tick: Callable | None = None) -> list[dict]:
        """Timeline events of the next moments. One tab at a time: tracing belongs to the whole browser."""
        rows: list[dict] = []
        done: list[bool] = []
        self.wire.on[(None, "Tracing.dataCollected")] = lambda p: rows.extend(p["value"])
        self.wire.on[(None, "Tracing.tracingComplete")] = lambda _: done.append(True)
        self.wire.call(
            "Tracing.start",
            {
                "traceConfig": {"includedCategories": ["devtools.timeline", "blink.user_timing"], "excludedCategories": ["*"]},
                "transferMode": "ReportEvents",
            },
        )
        self.sleep(seconds, tick)
        self.wire.call("Tracing.end")
        self.until(lambda: done, 15)
        return rows

    def close(self) -> None:
        try:
            self.wire.call("Target.disposeBrowserContext", {"browserContextId": self.context}, timeout=10)
        except (ForgeError, RuntimeError, OSError):
            pass  # the browser is going away with everything in it
        self.wire.sock.close()
