"""zig: a portable C/C++ compiler for PCs without one, so `setup sim` works anywhere."""
import os
import platform

from ..registry import component
from ..util import ForgeError, download, extract, home, run_proc, tools_dir, which

VERSION = "0.15.2"
PINS = {  # https://ziglang.org/download/index.json
    "x86_64-windows": ("zip", "3a0ed1e8799a2f8ce2a6e6290a9ff22e6906f8227865911fb7ddedc3cc14cb0c"),
    "x86_64-linux": ("tar.xz", "02aa270f183da276e5b5920b1dac44a63f1a49e55050ebde3aecc9eb82f93239"),
    "aarch64-linux": ("tar.xz", "958ed7d1e00d0ea76590d27666efbf7a932281b3d7ba0c6b01b0ff26498f667f"),
    "x86_64-macos": ("tar.xz", "375b6909fc1495d16fc2c7db9538f707456bfc3373b14ee83fdd3e22b3d43f7f"),
    "aarch64-macos": ("tar.xz", "3cc2bab367e185cdfb27501c4b30b1b0653c28d9f73df8dc91488e66ece5fa6b"),
}


def target() -> str:
    cpu = {"amd64": "x86_64", "x86_64": "x86_64", "arm64": "aarch64", "aarch64": "aarch64"}.get(platform.machine().lower(), platform.machine())
    return f"{cpu}-{'windows' if os.name == 'nt' else 'macos' if platform.system() == 'Darwin' else 'linux'}"


def probe() -> dict:
    for name in ("zig", "clang++", "g++"):
        path = which(name)
        if path:
            return {"ready": True, "path": path, "version": name}
    return {"ready": False, "fix": "fivemforge setup zig"}


@component("zig", "a C++ compiler for the test engine; ready when zig, clang or gcc is on this PC", probe, size="50 to 90 MB")
def install() -> dict:
    t = target()
    if t not in PINS:
        raise ForgeError(f"no zig download for {t}", "install clang or gcc from your system's packages")
    kind, sha = PINS[t]
    arc = home() / "cache" / f"zig-{t}-{VERSION}.{kind}"
    download(f"https://ziglang.org/download/{VERSION}/zig-{t}-{VERSION}.{kind}", arc, sha)
    dest = tools_dir() / "zig"
    extract(arc, dest, strip=1)
    arc.unlink()
    exe = dest / ("zig.exe" if os.name == "nt" else "zig")
    exe.chmod(0o755)
    r = run_proc([exe, "version"], timeout=60)
    if r["stdout"].strip() != VERSION:
        raise ForgeError(f"zig does not start: {(r['stderr'] or r['stdout'])[:300]}", "delete .forge/tools/zig and run the setup again")
    return {"path": str(exe), "version": VERSION}
