"""The big programs the forge builds with, for a PC that has none: a C++ compiler, the .NET SDK and Blender, as their makers publish them.

Each is one pinned archive, unpacked below .forge/tools. Nothing is installed into the system and no administrator is asked; deleting the
folder removes it. One that is already on the PC is used instead when it does the job.
"""
from __future__ import annotations

import os
import platform
import shutil
import sys
import tempfile
import time
from pathlib import Path

from .util import ForgeError, download, extract, home, load_json, run_proc, save_json, tail, tools_dir, which

ZIG, DOTNET, BLENDER = "0.17.1", "10.0.405", "5.3.1"
_ZIG = f"https://ziglang.org/download/{ZIG}/zig-{{}}-{ZIG}."
_DOTNET = f"https://builds.dotnet.microsoft.com/dotnet/Sdk/{DOTNET}/dotnet-sdk-{DOTNET}-"
_BLENDER = f"https://download.blender.org/release/Blender{BLENDER[:3]}/blender-{BLENDER}-"

# program -> system -> (address, checksum as its maker publishes it: ziglang.org/download/index.json, the release metadata of .NET, blender-*.sha256)
PINS: dict[str, dict[str, tuple[str, str]]] = {
    "zig": {t: (_ZIG.format(t) + end, sha) for t, end, sha in (
        ("x86_64-windows", "zip", "b03f477a1943673e02aca0f570e8030dffd536ce1f45cbc4d3326ec31159562e"),
        ("aarch64-windows", "zip", "4789895bdb1e312a2ea73b2a7c0a0cc8d2ab62ba6976e834a7c54cf443377c15"),
        ("x86_64-linux", "tar.xz", "3581863e3cbcfd0fce0efc682ce7e9e93da96668a977791d356a26d2a7e9b17a"),
        ("aarch64-linux", "tar.xz", "a1546d5646eb184437918d6635ca6b762a0e889eac09cef720ee7a1ed3fe7795"),
        ("x86_64-macos", "tar.xz", "9af07b20319fbd0c92ee46ad23e81d6a782b1aaea2cfb8dcbff35f1d2c7ddbb7"),
        ("aarch64-macos", "tar.xz", "75f1bc7a1e9852f17ec9a0c1895f767c4ec56d46bc8a834920eece1d0359dd8d"))},
    "dotnet": {t: (_DOTNET + end, "sha512:" + sha) for t, end, sha in (
        ("x86_64-windows", "win-x64.zip",
         "0f6f74b00a3a610520f722ae54ef00fdd5039df797eae23f42ed705a0d7d156759ca4aedbf888f5039d60d75e9a547e330e03e3f73a567a06c519fb09237c282"),
        ("aarch64-windows", "win-arm64.zip",
         "a96be4113967276934d3824b673339ed64eb1ec5420b101540453b7d47a235597885541de1cd0aba92d6b7ddb287d98681dbc9fa017cf431a66ec7dd20e6b8be"),
        ("x86_64-linux", "linux-x64.tar.gz",
         "04194d97c08e371b9a91fa0617ad23dc6b228d3f7c776201c01af1433d569f95f3f30c88c6617c3bbc70f54eb8b4c4333a8b02bdb3ec80fb684dce54e2a37da5"),
        ("aarch64-linux", "linux-arm64.tar.gz",
         "edd11c67120c01ca567547f5eaf018fbff6dad7f3bf09b2528b81f4e52c99aec931be3a486552578b988937ef3fabf7a097e9d9fdc91473c79503ae3cee8d7bb"),
        ("x86_64-macos", "osx-x64.tar.gz",
         "7bfabbb3225bf94932bbc22e2bd736b4198c4411845de25e0f20c890acc018d3748932e243110a378d328e4fef46869e484d74078b180fbf596f5ded22db77e5"),
        ("aarch64-macos", "osx-arm64.tar.gz",
         "4930fde3d05c805ea811953d18fdad639dc5b06d865a24a5cbfa19552ec136b5cd30795d73c9cac5df4ec7e3f8c9236df154d2edb3ee3adbee0156f674cf4543"))},
    # For macOS Blender comes as a disk image, for Linux on ARM not at all.
    "blender": {t: (_BLENDER + end, sha) for t, end, sha in (
        ("x86_64-windows", "windows-x64.zip", "7545c1e6e505297e8ba63d2cd6939daeba6c90c91946a8f6b7ef741e334b8005"),
        ("aarch64-windows", "windows-arm64.zip", "0519b2b280885396e6a509defa1262b43216243bc89a10c0b6c0c6959a61fbc2"),
        ("x86_64-linux", "linux-x64.tar.xz", "32949925325bb85ee4273ea4c05841aa7abad81c5549c1543409f6824bc182fe"))},
}
BY_HAND = {
    "zig": "install clang or gcc: macOS `xcode-select --install`, Debian and Ubuntu `sudo apt install clang`, Fedora `sudo dnf install clang`",
    "dotnet": "install the .NET SDK 10 from https://dotnet.microsoft.com/download",
    "blender": f"install Blender {BLENDER} from https://www.blender.org/download/, then `fivemforge config tools.blender=<path of the program>`",
}


def target() -> str:
    cpu = {"amd64": "x86_64", "arm64": "aarch64"}.get(platform.machine().lower(), platform.machine().lower())
    return f"{cpu}-{'windows' if os.name == 'nt' else 'macos' if sys.platform == 'darwin' else 'linux'}"


def portable(name: str) -> bool:
    """The forge can fetch this program for this system."""
    return target() in PINS[name]


def install(name: str) -> str:
    """Download and unpack one; -> its path, once it has answered."""
    if not portable(name):
        raise ForgeError(f"there is no download of {name} for {target()}", BY_HAND[name])
    url, sha = PINS[name][target()]
    archive = home() / "cache" / url.rpartition("/")[2]
    download(url, archive, sha)
    dest = tools_dir() / name
    extract(archive, dest, strip=0 if name == "dotnet" else 1)
    archive.unlink()
    exe = dest / (name + (".exe" if os.name == "nt" else ""))
    if os.name != "nt" and exe.is_file():
        exe.chmod(0o755)
    r = run_proc([exe, "version" if name == "zig" else "--version"], timeout=180, env=QUIET)
    if r["code"] != 0:
        raise ForgeError(f"{name} was unpacked but does not start: {' '.join(tail(r['stderr'] or r['stdout'], 3))}", BY_HAND[name])
    return str(exe)


# ---- what is on the PC and works -------------------------------------------------------------------------------------------

QUIET = {"DOTNET_CLI_TELEMETRY_OPTOUT": "1", "DOTNET_NOLOGO": "1", "DOTNET_SKIP_FIRST_TIME_EXPERIENCE": "1"}
# What the test engine asks of a compiler, small: headers of both languages, and a program that links and runs.
TRY = {"cpp": "#include <vector>\n#include <cmath>\n#include <atomic>\nint main() { std::vector<double> v(3, 4.0); return std::sqrt(v[2]) == 2.0 ? 0 : 1; }\n",
       "c": "#include <stdlib.h>\n#include <string.h>\nint main(void) { return strlen(\"ab\") == 2 ? 0 : 1; }\n"}


def compilers() -> list[tuple[list[str], list[str], str]]:
    """(C++ command, C command, name) of every one on this PC that can make a program."""
    zig, found = which("zig"), []
    if zig:
        found.append(([zig, "c++"], [zig, "cc"], "zig"))
    for cxx, cc in (("clang++", "clang"), ("g++", "gcc")):
        a, b = which(cxx), which(cc)
        if a and b:
            found.append(([a], [b], cxx))
    return [c for c in found if works(*c)]


def works(cxx: list[str], cc: list[str], name: str) -> bool:
    """Compiles, links and runs a few lines in each language: a clang without the headers of Visual Studio is on the PATH too, and would
    only fail after everything was downloaded. zig carries its own. A good answer is kept, a bad one for an hour: headers get installed."""
    if name == "zig":
        return True
    memo = home() / "cache" / "compilers.json"
    seen = load_json(memo) if memo.is_file() else {}
    s = os.stat(cxx[0])
    key = f"{cxx[0]} {s.st_size} {s.st_mtime_ns}"
    if not seen.get(key) or 1 < seen[key] < time.time() - 3600:
        good = all(_makes([*command, *(["-static"] if name == "g++" and os.name == "nt" else [])], end) for command, end in ((cxx, "cpp"), (cc, "c")))
        seen[key] = 1 if good else int(time.time())
        save_json(memo, seen)
    return seen[key] == 1


def _makes(command: list[str], end: str) -> bool:
    with tempfile.TemporaryDirectory(prefix="forge-cc-") as d:
        source, program = Path(d) / f"try.{end}", Path(d) / "try.exe"
        source.write_text(TRY[end])
        try:
            return run_proc([*command, source, "-o", program], timeout=300)["code"] == 0 and run_proc([program], timeout=60)["code"] == 0
        except ForgeError:
            return False


def compiler_probe() -> dict:
    found = compilers()
    return {"ready": True, "path": found[0][0][0], "version": found[0][2]} if found else {"ready": False, "fix": "fivemforge setup zig"}


def sdk() -> tuple[str, int] | None:
    """(program, newest version) of the .NET SDK. A PC that only plays has the runtime: `dotnet` answers, but cannot build."""
    for exe in dict.fromkeys(filter(None, (which("dotnet"), str(tools_dir() / "dotnet" / ("dotnet.exe" if os.name == "nt" else "dotnet"))))):
        if not Path(exe).is_file():
            continue
        majors = [int(line.split(".")[0]) for line in run_proc([exe, "--list-sdks"], timeout=60, env=QUIET)["stdout"].splitlines() if line[:1].isdigit()]
        if majors and max(majors) >= 8:
            return exe, max(majors)
    return None


def sdk_probe() -> dict:
    found = sdk()
    return {"ready": True, "path": found[0], "version": f"SDK {found[1]}"} if found else {"ready": False, "fix": "fivemforge setup dotnet"}


def remove(name: str) -> None:
    shutil.rmtree(tools_dir() / name, ignore_errors=True)
