"""What the forge puts outside its own folder, in one place for the installer, the uninstaller and doctor: a launcher, its folder on the PATH,
and a copy of the skill for every AI agent on this PC. Everything else stays in the forge's own folder.
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from .util import NO_WINDOW, ROOT, ForgeError, home, is_checkout, is_plugin, run_proc, sha256, write_bytes

WINDOWS = os.name == "nt"
SKILL = "fivem-forge"


def _local() -> Path:
    return Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData/Local")


def bin_dir() -> Path:
    return _local() / "FiveMForge" / "bin" if WINDOWS else Path.home() / ".local" / "bin"


# ---- the skill -------------------------------------------------------------------------------------------------------------

def agent_folders() -> list[Path]:
    """The folders where the agents on this PC keep their skills. One without a home folder is not here."""
    homes = [Path.home() / ".claude", Path.home() / ".agents", _local() / "hermes" if WINDOWS else Path.home() / ".hermes"]
    return [h / "skills" for h in homes if h.is_dir()]


def _tree(folder: Path) -> dict[str, str]:
    return {p.relative_to(folder).as_posix(): sha256(p) for p in folder.rglob("*") if p.is_file()}


def skills() -> list[dict]:
    """[{path, state}] of the installed copies: `match`, or `differs` by content, never by version stamp."""
    src = ROOT / "skills" / SKILL
    if not is_checkout() or not src.is_dir():
        return []
    want = _tree(src)
    return [{"path": str(d / SKILL), "state": "match" if _tree(d / SKILL) == want else "differs"} for d in agent_folders() if (d / SKILL).is_dir()]


def _keep(skill: Path) -> str:
    """A copy that somebody changed goes into the temporary folder before it is taken away; -> where."""
    if _tree(skill) == _tree(ROOT / "skills" / SKILL):
        return ""
    kept = Path(tempfile.gettempdir()) / f"fivemforge-skill-backup-{time.strftime('%Y%m%d-%H%M%S')}-{os.getpid()}-{skill.parent.parent.name.strip('.')}"
    return str(shutil.copytree(skill, kept, dirs_exist_ok=True))


def put_skill(folder: Path) -> str:
    """Copies the skill into one of agent_folders()."""
    src, dst = ROOT / "skills" / SKILL, folder / SKILL
    if dst.is_dir():
        if _tree(dst) == _tree(src):
            return str(dst)
        _keep(dst)
        shutil.rmtree(dst)
    shutil.copytree(src, dst)
    return str(dst)


# ---- the PATH of the user ---------------------------------------------------------------------------------------------------

def _user_path(change=None) -> str:
    """The Path of this user in the registry; change(folders) returns the new list. The variables in it (%USERPROFILE%) stay what they are,
    which setx and PowerShell do not promise."""
    import winreg
    with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, "Environment", 0, winreg.KEY_READ | (winreg.KEY_WRITE if change else 0)) as key:
        try:
            text, kind = winreg.QueryValueEx(key, "Path")
        except FileNotFoundError:
            text, kind = "", winreg.REG_EXPAND_SZ
        folders = [f for f in text.split(";") if f]
        new = change(folders) if change else folders
        if new != folders:
            winreg.SetValueEx(key, "Path", 0, kind, ";".join(new))
            _tell_windows()
    return ";".join(new)


def _tell_windows() -> None:
    """New windows read the changed variable at once, without signing out."""
    import ctypes
    ctypes.windll.user32.SendMessageTimeoutW(0xFFFF, 0x001A, 0, "Environment", 0x0002, 3000, ctypes.byref(ctypes.c_size_t()))


def _same(a: str, b: Path) -> bool:
    return os.path.normcase(os.path.expandvars(a).rstrip("\\/")) == os.path.normcase(str(b).rstrip("\\/"))


def on_the_path() -> bool:
    here = [f for f in os.environ.get("PATH", "").split(os.pathsep) if f]
    if WINDOWS:
        here += _user_path().split(";")
    return any(_same(f, bin_dir()) for f in here)


# ---- the launcher -----------------------------------------------------------------------------------------------------------

def launchers() -> dict[Path, bytes]:
    """The files in bin_dir(), as they have to be for this folder of the forge."""
    root = str(ROOT)
    shell = "#!/bin/sh\nexec sh '" + root.replace("\\", "/").replace("'", "'\\''") + "/fivemforge' \"$@\"\n"
    out = {bin_dir() / "fivemforge": shell.encode()}      # Git Bash needs it too: it cannot pass quoted arguments through a .cmd
    if WINDOWS:
        # The last line is one line on purpose: `fivemforge uninstall` deletes this file while cmd.exe is still reading it.
        text = "@echo off\r\n" + ("" if root.isascii() else "chcp 65001 >nul\r\n") + f'call "{root}\\fivemforge.cmd" %* & exit /b\r\n'
        out[bin_dir() / "fivemforge.cmd"] = text.encode()
    return out


def launcher_target() -> Path | None:
    """The folder of the forge that `fivemforge` on this PC starts; None when no launcher is installed."""
    file = bin_dir() / "fivemforge"
    m = re.search(r"exec sh '(.+)/fivemforge' ", file.read_text(encoding="utf-8", errors="replace")) if file.is_file() else None
    return Path(m[1].replace("'\\''", "'")) if m else None


def _own_python() -> bool:
    """The forge runs on the Python it brought (.forge/tools/python): that one needs no .venv to stay the same."""
    return Path(sys.executable).resolve().is_relative_to((ROOT / ".forge" / "tools" / "python").resolve())


def _venv() -> None:
    """A .venv beside the source keeps the forge on this Python when the PATH changes. It holds no packages."""
    folder = ROOT / ".venv"
    if _own_python() or Path(sys.executable).is_relative_to(folder):
        return
    r = run_proc([getattr(sys, "_base_executable", "") or sys.executable, "-I", "-m", "venv", "--without-pip", folder], timeout=300)
    if r["code"] != 0:
        shutil.rmtree(folder, ignore_errors=True)       # half of one would be preferred by the launcher
        raise ForgeError(f"no virtual environment: {(r['stderr'] or r['stdout']).strip()[-300:]}",
                         "Debian and Ubuntu keep it in a package of its own: sudo apt install python3-venv")


def _answers() -> str:
    """What the launcher that was just written says, called from a folder that is not this one."""
    script = str(bin_dir() / ("fivemforge.cmd" if WINDOWS else "fivemforge"))
    with tempfile.TemporaryDirectory(prefix="forge-") as elsewhere:
        line = [os.environ.get("COMSPEC", "cmd.exe"), "/d", "/c", script, "--version"] if WINDOWS else [script, "--version"]
        env = {k: v for k, v in os.environ.items() if k not in ("PYTHONPATH", "PYTHONSAFEPATH")}
        r = subprocess.run(line, cwd=elsewhere, env=env, capture_output=True, timeout=120, creationflags=NO_WINDOW, stdin=subprocess.DEVNULL)
    text = r.stdout.decode("utf-8", "replace").strip()
    if r.returncode != 0 or not re.fullmatch(r"\d+\.\d+\.\d+\S*", text):
        raise ForgeError(f"the installed launcher does not work: {script}", (r.stderr.decode("utf-8", "replace") or text).strip()[-400:] or "run the installer again")
    return text


def plan(path: bool = True, skill: bool = True) -> dict:
    """What install() would write, for a look before it."""
    return {"python": sys.executable, "launcher": str(bin_dir()), "path": bool(path and not on_the_path()),
            "skills": [str(d / SKILL) for d in agent_folders()] if skill else [],
            **({} if _own_python() else {"venv": str(ROOT / ".venv")})}


def install(path: bool = True, skill: bool = True) -> dict:
    if is_plugin():
        raise ForgeError("this forge is the plugin of an AI agent, which has the command and the skill already; its folder changes with every version",
                         "for the command in terminals of your own: download the zip from https://github.com/SenjuWoo/FiveM-Forge/releases/latest and start START-HERE.bat")
    if not is_checkout():
        raise ForgeError("this forge was installed as a Python package, there is no folder to link", "`python -m fivemforge` runs it")
    _venv()
    for file, data in launchers().items():
        write_bytes(file, data)
        if not WINDOWS:
            file.chmod(0o755)
    out: dict = {"version": _answers(), "launcher": str(bin_dir())}
    if path and not on_the_path():
        if WINDOWS:
            _user_path(lambda folders: [*folders, str(bin_dir())])
            out["path"] = "added; a new terminal window knows `fivemforge`"
        else:
            out["path"] = f"{bin_dir()} is not on your PATH: add the line  export PATH=\"$HOME/.local/bin:$PATH\"  to ~/.profile, or ~/.zprofile on macOS"
    if skill:
        out["skills"] = [put_skill(d) for d in agent_folders()]
        if not out["skills"]:
            out["no_agent"] = (f"no folder of an AI agent found: copy {ROOT / 'skills' / SKILL} into its skills folder, or register the MCP server: "
                               f"\"{sys.executable}\" \"{ROOT / 'forge_mcp.py'}\"")
    return out


def uninstall(path: bool = True, skill: bool = True) -> dict:
    """Takes away what install() made. The forge's own folder stays: the person deletes it."""
    gone, kept = [], []
    if path and WINDOWS:
        _user_path(lambda folders: [f for f in folders if not _same(f, bin_dir())])
        gone.append("PATH entry")
    for file in (*launchers(), *([bin_dir()] if WINDOWS else [])):
        if file.is_dir() and not any(file.iterdir()):
            file.rmdir()
            if file.parent.is_dir() and not any(file.parent.iterdir()):
                file.parent.rmdir()
        elif file.is_file():
            file.unlink()
            gone.append(str(file))
    if skill:
        for d in agent_folders():
            if (d / SKILL).is_dir():
                kept.append(_keep(d / SKILL))
                shutil.rmtree(d / SKILL)
                gone.append(str(d / SKILL))
    kept = [k for k in kept if k]
    return {"removed": gone, **({"changed_copies_of_the_skill": kept} if kept else {}), "left": str(ROOT) if is_checkout() else str(home())}
