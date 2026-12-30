"""Puts the files a wheel needs from beside the package into it, as fivemforge/_root. Everything else stands in pyproject.toml."""
import shutil
from pathlib import Path

from setuptools import setup
from setuptools.command.build_py import build_py

HERE = Path(__file__).resolve().parent
BRING = ("native", "dotnet", "skills", "upstreams.json", "forge_mcp.py", "src/start.py", "AGENTS.md", "LICENSE", "THIRD-PARTY.md")
SKIP = shutil.ignore_patterns("bin", "obj", "__pycache__")


class Build(build_py):
    def run(self):
        super().run()
        if self.editable_mode:
            return
        root = Path(self.build_lib) / "fivemforge" / "_root"
        for name in BRING:
            source, to = HERE / name, root / name
            to.parent.mkdir(parents=True, exist_ok=True)
            if source.is_dir():
                shutil.copytree(source, to, dirs_exist_ok=True, ignore=SKIP)
            else:
                shutil.copy2(source, to)


setup(cmdclass={"build_py": Build})
