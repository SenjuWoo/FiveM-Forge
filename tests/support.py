"""Shared helpers for the test modules."""
import contextlib
import io
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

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
