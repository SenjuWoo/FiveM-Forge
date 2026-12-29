"""Shared helpers for the test modules."""
import contextlib
import io
import json
import os
import shutil
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
FIXTURES = ROOT / "tests" / "fixtures"
sys.path.insert(0, str(ROOT / "src"))
sys.path.append(str(ROOT))      # forge_mcp

from fivemforge import cli  # noqa: E402
from fivemforge.registry import COMPONENTS, load  # noqa: E402
from fivemforge.util import home  # noqa: E402

FRAMEWORKS = home() / "frameworks"


def run(*argv, code: int | None = None) -> dict:
    """Run a command in this process and return its JSON. `code` asserts the exit code; the dict also has `_exit`."""
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        got = cli.main([str(a) for a in argv])
    data = json.loads(out.getvalue())
    if code is not None and got != code:
        raise AssertionError(f"fivemforge {' '.join(map(str, argv))}: exit {got}, expected {code}\n{json.dumps(data, indent=1)[:5000]}")
    if isinstance(data, dict):
        data["_exit"] = got
    return data


def answer(*argv) -> dict:
    """The same without stdout in between, for calls that run side by side in threads."""
    return cli.answer([str(a) for a in argv])


def repository(folder: Path) -> Path:
    """An empty git repository with somebody to commit in it. Written by hand: `git init` and three `git config` are four programs to start,
    in hundreds of tests, and starting one is what takes long on Windows."""
    made = Path(folder) / ".git"
    for sub in ("objects/info", "objects/pack", "refs/heads", "refs/tags"):
        (made / sub).mkdir(parents=True)
    (made / "HEAD").write_bytes(b"ref: refs/heads/main\n")
    (made / "config").write_text(f"[core]\nrepositoryformatversion = 0\nbare = false\nautocrlf = false\nfilemode = {str(os.name != 'nt').lower()}\n"
                                 f"ignorecase = {str(os.name == 'nt').lower()}\n[user]\nname = Test\nemail = t@example.invalid\n[commit]\ngpgsign = false\n")
    return Path(folder)


def one_browser() -> None:
    """`setUpModule = one_browser`: every `ui` of the module uses one browser per edition and thread. Starting and ending one takes longer than most pages,
    and each tab has a storage of its own anyway. One that stopped answering is replaced."""
    from fivemforge import uishot
    kept, start, lock = {}, uishot.start, threading.Lock()

    def shared(*how, **more):
        key = (threading.get_ident(), how, tuple(sorted(more.items())))      # Chromium measures the work of one page at a time
        with lock:
            if key in kept:
                try:
                    kept[key].wire.call("Browser.getVersion")
                    return kept[key]
                except Exception:  # noqa: BLE001 - whatever is wrong with it, a new one is the answer
                    uishot.Browser.close(kept.pop(key))
            kept[key] = browser = start(*how, **more)
            browser.close = lambda: None
            return browser

    def end():
        for browser in kept.values():
            uishot.Browser.close(browser)
    patch = mock.patch.object(uishot, "start", shared)
    patch.start()
    unittest.addModuleCleanup(end)
    unittest.addModuleCleanup(patch.stop)


def ready(component: str) -> bool:
    load()
    return bool(COMPONENTS[component].probe().get("ready"))


def needs(*components: str):
    """Skip a test (or class) unless these optional components are installed."""
    missing = [c for c in components if not ready(c)]
    return unittest.skipIf(missing, f"fivemforge setup {' '.join(missing)}")


class Temp(unittest.TestCase):
    """A test case with an empty folder in self.dir."""

    def setUp(self):
        self.dir = Path(tempfile.mkdtemp(prefix="forge-test-")).resolve()
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)

    def write(self, rel: str, text: str) -> Path:
        p = self.dir / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8", newline="\n")
        return p

    def resource(self, name: str, files: dict[str, str], manifest: str = "") -> Path:
        """A resource whose manifest lists client*.lua, server*.lua and shared*.lua by name, plus the extra lines given."""
        lines = ["fx_version 'cerulean'", "game 'gta5'", "version '1.0.0'"]
        lines += [f"{k}_script '{f}'" for f in files for k in ("shared", "client", "server") if f.split("/")[-1].startswith(k) and f.endswith(".lua")]
        self.write(f"{name}/fxmanifest.lua", "\n".join([*lines, manifest, ""]))
        for f, text in files.items():
            self.write(f"{name}/{f}", text)
        return self.dir / name
