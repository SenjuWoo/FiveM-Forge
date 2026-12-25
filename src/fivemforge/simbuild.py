"""Builds the test engine: FiveM's own Lua VM (citizenfx/lua) with its msgpack and JSON bindings, plus native/cfxhost.cpp.

Every source is pinned. zig, clang or gcc all work; the result is one small program in <home>/tools/sim, next to
FiveM's own scheduler.lua and deferred.lua, which the engine loads unmodified.
"""
from __future__ import annotations

import hashlib
import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from .util import PKG, ROOT, ForgeError, download, extract, github_tar, home, is_checkout, run_proc, tail, tools_dir, which, write_bytes

SOURCES = {  # folder -> (repository, commit)
    "lua": ("citizenfx/lua", "4b086dc082da96a8e21aaa38ef7c0f4a7697f2a4"),
    "glm": ("citizenfx/glm", "c1b4c6b60135d5c286052b4affaf5b330a057c8c"),
    "lua-cmsgpack": ("citizenfx/lua-cmsgpack", "f46b4a3a7f5fb9d9a05f994ae717a5bb9a3f7122"),
    "lua-rapidjson": ("citizenfx/lua-rapidjson", "60f4dd4e3f04c64e04d74b69c1ff41397fc01e53"),
    "msgpack-c": ("msgpack/msgpack-c", "551308ae1068be1d122ec20e319fc9ead7900747"),
    "rapidjson": ("miloyip/rapidjson", "bfdcf4911047688fec49014d575433e2e5eb05be"),
}
SQLITE = ("https://sqlite.org/2026/sqlite-amalgamation-3550000.zip",
          "d1ae05ff834bde94ce8d795034d3727ea12fae09711b96703539ba580b824214")  # SHA3-256, as sqlite.org publishes it
RUNTIME_COMMIT = "7ed0acb05ce13a581b6b244ccddee724dfe4a9ea"  # citizenfx/fivem, for the two scheduler files
RUNTIME = {"scheduler.lua": "edd102feb7db9793c88d027f742219f892a4f0fa02ea6925da4605b0deeb0677",
           "deferred.lua": "374d1d8104267a4d102df22f9a0a7d2d441a23f77142df2ee4ebdb51268de8d7"}

DEFINES = """MAKE_LIB NOMINMAX LUA_USE_LONGJMP LUA_COMPAT_MATHLIB LUA_SANDBOX LUA_C99_MATHLIB GRIT_POWER_COMPOUND GRIT_POWER_INTABLE
GRIT_POWER_TABINIT GRIT_POWER_SAFENAV GRIT_POWER_CCOMMENT GRIT_POWER_DEFER_OLD GRIT_POWER_JOAAT GRIT_POWER_EACH GRIT_POWER_WOW
GRIT_POWER_CHRONO GRIT_COMPAT_IPAIRS GRIT_POWER_BLOB GLM_ENABLE_EXPERIMENTAL GLM_FORCE_INLINE GLM_FORCE_Z_UP LUA_GLM_INCLUDE_ALL
LUA_GLM_ALIASES LUA_GLM_GEOM_EXTENSIONS LUA_GLM_RECYCLE LUA_INCLUDE_LIBGLM LUA_COMPILED_AS_HPP LUACMSGPACK_COMPAT
LUA_RAPIDJSON_SANITIZE_KEYS LUA_RAPIDJSON_ALLOCATOR GLM_FORCE_DEFAULT_ALIGNED_GENTYPES""".split()
SQLITE_DEFINES = ["SQLITE_THREADSAFE=0", "SQLITE_OMIT_LOAD_EXTENSION", "SQLITE_ENABLE_MATH_FUNCTIONS", "SQLITE_DQS=3", "SQLITE_DEFAULT_MEMSTATUS=0"]


def native_dir() -> Path:
    return ROOT / "native" if is_checkout() else PKG / "native"


def sim_dir() -> Path:
    return tools_dir() / "sim"


def exe() -> Path:
    return sim_dir() / ("cfxhost.exe" if os.name == "nt" else "cfxhost")


def stamp() -> str:
    """Changes when our C++ or any pin changes, so an old build is noticed."""
    h = hashlib.sha256(repr((SOURCES, SQLITE, RUNTIME_COMMIT, DEFINES, SQLITE_DEFINES)).encode())
    for f in sorted(native_dir().glob("*.cpp")):
        h.update(f.read_bytes().replace(b"\r\n", b"\n"))
    return h.hexdigest()[:16]


def probe() -> dict:
    p, mark = exe(), sim_dir() / "stamp"
    if not p.is_file():
        return {"ready": False, "fix": "fivemforge setup sim"}
    if mark.is_file() and native_dir().is_dir() and mark.read_text(encoding="utf-8") != stamp():
        return {"ready": True, "path": str(p), "version": "older than this checkout", "fix": "fivemforge setup sim"}
    return {"ready": True, "path": str(p), "version": "CfxLua 5.4.9"}


def require() -> Path:
    if not exe().is_file():
        raise ForgeError("the test engine is not built yet", "build it once (about a minute; needs zig, clang or gcc)", next="fivemforge setup sim")
    return exe()


def compilers() -> list[tuple[list[str], list[str], str]]:
    """(C++ command, C command, name) of every one on this PC. The first need not work: an older clang refuses the headers of a newer Visual Studio."""
    zig, found = which("zig"), []
    if zig:
        found.append(([zig, "c++"], [zig, "cc"], "zig"))
    for cxx, cc in (("clang++", "clang"), ("g++", "gcc")):
        a, b = which(cxx), which(cc)
        if a and b:
            found.append(([a], [b], cxx))
    if found:
        return found
    raise ForgeError("no C++ compiler found", "install one: `fivemforge setup zig` downloads the portable zig compiler", next="fivemforge setup zig")


def _msgpack_headers(root: Path) -> None:
    for name in ("sysdep", "pack_template"):
        text = (root / "cmake" / f"{name}.h.in").read_text(encoding="utf-8")
        text = text.replace("@MSGPACK_ENDIAN_BIG_BYTE@", "0").replace("@MSGPACK_ENDIAN_LITTLE_BYTE@", "1")
        write_bytes(root / "include" / "msgpack" / f"{name}.h", text.encode())


def _sqlite(root: Path) -> Path:
    dest = root / "sqlite"
    if (dest / "sqlite3.c").is_file():
        return dest
    arc = root / "sqlite.zip"
    download(SQLITE[0], arc)
    got = hashlib.sha3_256(arc.read_bytes()).hexdigest()
    if got != SQLITE[1]:
        arc.unlink()
        raise ForgeError(f"the SQLite download does not match its published hash ({got})", "try again later; do not use this file")
    extract(arc, dest, strip=1)
    arc.unlink()
    return dest


def sources(root: Path) -> None:
    def one(item):
        name, (repo, commit) = item
        github_tar(repo, commit, root / name)
    with ThreadPoolExecutor(7) as pool:
        jobs = list(pool.map(one, SOURCES.items()))
        jobs.append(pool.submit(_sqlite, root).result())
    _msgpack_headers(root / "msgpack-c")


def install(**_) -> dict:
    able = compilers()
    src = home() / "cache" / "sim-src"
    sources(src)
    failed = []
    for c in able:
        try:
            return _build(src, *c)
        except ForgeError as e:
            failed.append(e)
    raise ForgeError("; ".join(str(e) for e in failed), "the portable zig compiler builds it on every PC. The first compiler said:\n" + str(failed[0].fix),
                     next="fivemforge setup zig sim") from failed[0]


def _build(src: Path, cxx: list[str], cc: list[str], name: str) -> dict:
    lua, nat = src / "lua", native_dir()
    inc = [lua, lua / "libs" / "glm-binding", src / "glm", src / "lua-cmsgpack" / "src", src / "lua-rapidjson" / "src",
           src / "msgpack-c" / "include", src / "rapidjson" / "include", src / "sqlite"]
    flags = ["-O2", "-w", "-fno-sanitize=undefined"] + [f"-I{p}" for p in inc]
    if os.uname().machine in ("x86_64", "AMD64") if hasattr(os, "uname") else True:
        flags.append("-DGLM_FORCE_SSE2")
    defs = [f"-D{d}" for d in DEFINES]
    obj = src / "obj"
    obj.mkdir(parents=True, exist_ok=True)
    jobs = [(cxx + ["-std=c++14", *flags, *defs, "-c", str(f)], f.stem) for f in
            (nat / "cfxlua_unit.cpp", nat / "cfxhost.cpp", nat / "cfxhost_db.cpp", src / "lua-rapidjson" / "src" / "lua_rapidjson.cpp")]
    jobs.append((cxx + ["-std=c++14", *flags, *defs, "-x", "c++", "-c", str(src / "lua-cmsgpack" / "src" / "lua_cmsgpack.c")], "lua_cmsgpack"))
    jobs += [(cc + [*flags, "-DMSGPACK_DLLEXPORT=", "-c", str(src / "msgpack-c" / "src" / f"{n}.c")], f"mp_{n}")
             for n in ("unpack", "version", "vrefbuffer", "zone", "objectc")]
    jobs.append((cc + ["-O1", "-w", "-fno-sanitize=undefined", *[f"-D{d}" for d in SQLITE_DEFINES], "-c", str(src / "sqlite" / "sqlite3.c")], "sqlite3"))

    def build(job):
        argv, stem = job
        # Pinned sources never change, so an object is reused until its command line or our own file does.
        key = hashlib.sha256(repr(argv).encode() + stamp().encode() * stem.startswith("cfx") + repr(SOURCES).encode()).hexdigest()[:12]
        out = obj / f"{stem}-{key}.o"
        if out.is_file():
            return str(out)
        part = out.with_suffix(".part")
        r = run_proc([*argv, "-o", part], timeout=900)
        if r["code"] != 0:
            raise ForgeError(f"{stem} did not compile with {name}", "\n".join(tail(r["stderr"], 15)))
        part.replace(out)
        return str(out)

    with ThreadPoolExecutor(max(2, min(8, (os.cpu_count() or 4) - 2))) as pool:
        objects = list(pool.map(build, jobs))
    sim_dir().mkdir(parents=True, exist_ok=True)
    tmp = obj / exe().name
    own = (["-static"] if name == "g++" else []) if os.name == "nt" else ["-lm", "-lpthread", "-ldl"]     # gcc on Windows: without its DLLs
    link = run_proc([*cxx, "-O2", *objects, "-o", tmp, *own], timeout=600)
    if link["code"] != 0:
        raise ForgeError("the test engine did not link", "\n".join(tail(link["stderr"], 15)))
    write_bytes(exe(), tmp.read_bytes())
    if os.name != "nt":
        exe().chmod(0o755)
    for f, sha in RUNTIME.items():
        download(f"https://raw.githubusercontent.com/citizenfx/fivem/{RUNTIME_COMMIT}/data/shared/citizen/scripting/lua/{f}", sim_dir() / "lua" / f, sha)
    check = run_proc([exe(), "version"], timeout=60)
    if check["code"] != 0:
        raise ForgeError("the test engine was built but does not start", "\n".join(tail(check["stderr"] or check["stdout"])))
    write_bytes(sim_dir() / "stamp", stamp().encode())
    return {"built": str(exe()), "version": check["stdout"].strip(), "compiler": name, "bytes": exe().stat().st_size}
