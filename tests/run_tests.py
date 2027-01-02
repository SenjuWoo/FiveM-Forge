"""Run the suite: python tests/run_tests.py [-k TEXT] [--offline] [--slow N] [--report FILE] [module ...]

Every test_*.py runs in its own process, several at a time, so one slow or broken module neither holds up nor hides the
others. Prints one line per module, the full output only of failures, and every skipped test with its reason. --offline
forbids the forge to download anything meanwhile, --slow names the N slowest tests. Exit 1 when anything failed.

--report writes a JSON file that nobody's pipe can shorten: the exit code, every failure with its whole output, every
skip with its reason, and the commit with the state of the tree before and after. A tree that changed meanwhile fails the
run: its result would belong to no version.
"""
import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

HERE = Path(__file__).resolve().parent
# These start first: a long one that begins last keeps everybody waiting. The order comes from `--slow`; a wrong one only costs time.
LONG = ("test_ui_templates", "test_looked", "test_map_open", "test_templates", "test_server", "test_probe", "test_ui", "test_mapedit", "test_looks",
        "test_recipes", "test_optimize", "test_agent_contract", "test_maps", "test_frameworks", "test_host", "test_operations",
        "test_operations_recipe", "test_real", "test_lint", "test_panel_activity", "test_people", "test_audio", "test_mlo_make", "test_assets",
        "test_host_sync", "test_mailbox", "test_live_update", "test_motions", "test_clothing", "test_ship_to_server")

# Hundreds of small repositories that nobody keeps: no waiting for the disk, no tidying up, no asking for a signature.
GIT_CONFIG = {"core.fsync": "none", "gc.auto": "0", "maintenance.auto": "false", "commit.gpgsign": "false", "tag.gpgsign": "false"}
GIT = {"GIT_CONFIG_COUNT": str(len(GIT_CONFIG))} | {f"GIT_CONFIG_{part}_{i}": x for i, kv in enumerate(GIT_CONFIG.items()) for part, x in zip(("KEY", "VALUE"), kv)}


# A module that hangs says where: shortly before its time is up every thread prints its stack.
START = "import faulthandler, sys, unittest; faulthandler.dump_traceback_later(float(sys.argv.pop(1)), exit=True); unittest.main(module=None)"


def one(module: str, pattern: str | None, timeout: float) -> tuple[str, int, str, float]:
    argv = [sys.executable, "-c", START, str(timeout - min(15, timeout / 10)), "-v", "--durations", "15", *(["-k", pattern] if pattern else []), module]
    env = dict(os.environ, PYTHONPATH=os.pathsep.join([str(HERE.parent / "src"), str(HERE)]), PYTHONUTF8="1", PYTHONDONTWRITEBYTECODE="1", **GIT)
    t = time.time()
    try:
        r = subprocess.run(argv, cwd=HERE, env=env, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout)
        code, out = r.returncode, r.stdout + r.stderr
    except subprocess.TimeoutExpired as e:
        code, out = 1, f"timed out after {timeout:.0f} s: something it started holds its output open\n" + "".join((x or b"").decode("utf-8", "replace")[-5000:] for x in (e.stdout, e.stderr))
    return module, code, out, time.time() - t


def skips(module: str, out: str) -> list[str]:
    """`module test: reason` for each skipped test; unittest prints a test's docstring on a line of its own."""
    found, test = [], ""
    for line in out.splitlines():
        if m := re.match(r"(\w+) \([\w.]+\)", line):
            test = m[1]
        if m := re.search(r"\.\.\. skipped (['\"])(.*)\1$", line):
            found.append(f"  {module} {test}: {m[2]}")
    return found


def durations(module: str, out: str) -> list[tuple[float, str]]:
    return [(float(m[1]), f"{module} {m[2]}") for m in re.finditer(r"^(\d+\.\d+)s\s+(?:setUp\w*:? *)?(\w+) ?\(?", out.partition("Slowest test durations")[2], re.M)]


def tree() -> dict:
    """The commit, what differs from it, and one hash over the content of every file that is tracked or could be."""
    def git(*argv):
        return subprocess.run(["git", *argv], cwd=HERE.parent, capture_output=True, text=True, encoding="utf-8", errors="replace").stdout
    h = hashlib.sha256()
    for f in sorted(set(git("ls-files", "-z", "-c", "-o", "--exclude-standard").split("\0")) - {""}):
        path = HERE.parent / f
        h.update(f.encode() + b"\0" + (hashlib.sha256(path.read_bytes()).digest() if path.is_file() else b"gone"))
    return {"commit": git("rev-parse", "HEAD").strip(), "changes": git("status", "--porcelain").splitlines(), "content": h.hexdigest()}


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("modules", nargs="*", help="test_sim, tests/test_sim.py ...; none = all")
    p.add_argument("-k", dest="pattern", help="only tests whose name contains this")
    p.add_argument("-j", type=int, default=max(2, min(8, os.cpu_count() or 4)), help="modules at a time")
    p.add_argument("--timeout", type=float, default=1800, help="seconds for one module; a busy PC needs five times as long as a free one")
    p.add_argument("--offline", action="store_true", help="no downloads during the run (FIVEM_FORGE_OFFLINE=1)")
    p.add_argument("--needs", default="", metavar="ID,ID", help="only modules with a test that needs one of these components")
    p.add_argument("--slow", type=int, default=0, metavar="N", help="name the N slowest tests")
    p.add_argument("--report", type=Path, help="write the whole result to this JSON file (outside the repository or ignored by it)")
    a = p.parse_args()
    sys.stdout.reconfigure(errors="replace")      # a console of Windows does not know every letter of a test
    if a.offline:
        os.environ["FIVEM_FORGE_OFFLINE"] = "1"
    before = tree() if a.report else None
    names = [Path(m).stem for m in a.modules] or sorted(f.stem for f in HERE.glob("test_*.py"))
    if a.needs:
        ids = "|".join(a.needs.split(","))
        names = [n for n in names if re.search(rf"\b(?:needs|ready)\([^)]*[\"'](?:{ids})[\"']", (HERE / f"{n}.py").read_text(encoding="utf-8"))]
    names.sort(key=lambda n: LONG.index(n) if n in LONG else len(LONG))
    slow: list[tuple[float, str]] = []
    failed, reasons, rows, total, skipped, t0 = [], [], [], 0, 0, time.time()
    with ThreadPoolExecutor(a.j) as pool:
        for job in as_completed([pool.submit(one, n, a.pattern, a.timeout) for n in names]):
            name, code, out, seconds = job.result()
            ran = int((re.search(r"Ran (\d+) test", out) or [0, 0])[1])
            skip = int((re.search(r"skipped=(\d+)", out) or [0, 0])[1])
            total, skipped = total + ran, skipped + skip
            reasons += skips(name, out)
            slow += durations(name, out)
            if a.pattern and (code == 5 or code and "NO TESTS RAN" in out):  # -k matched nothing here
                continue
            rows.append({"module": name, "exit": code, "tests": ran, "skipped": skip, "seconds": round(seconds, 1), **({"output": out} if code else {})})
            print(f"{'FAIL' if code else 'ok  '} {name}: {ran} tests{f', {skip} skipped' if skip else ''}, {seconds:.1f} s", flush=True)
            if code:
                failed.append(name)
                print(out.strip() if len(out) < 6000 else f"[the last 6000 of {len(out)} characters; --report keeps all]\n{out.strip()[-6000:]}", flush=True)
    if reasons:
        print("\nskipped:\n" + "\n".join(sorted(reasons)))
    if a.slow:
        print("\nslowest:\n" + "\n".join(f"  {s:6.1f} s  {name}" for s, name in sorted(slow, reverse=True)[:a.slow]))
    print(f"\n{total} tests, {skipped} skipped, {len(failed)} failed modules{': ' + ', '.join(sorted(failed)) if failed else ''}, {time.time() - t0:.1f} s")
    code = 1 if failed or not total else 0
    if skipped != len(reasons):
        print(f"{skipped} tests skipped, but {len(reasons)} reasons were read")
        code = 1
    if a.report:
        after = tree()
        if after != before:
            print("the tree changed during the run: this result belongs to no version")
            code = 1
        a.report.parent.mkdir(parents=True, exist_ok=True)
        a.report.write_text(json.dumps({"exit": code, "argv": sys.argv[1:], "tests": total, "skipped": skipped, "failed_modules": sorted(failed),
                                        "skips": sorted(r.strip() for r in reasons), "tree_unchanged": after == before, "before": before, "after": after,
                                        "modules": sorted(rows, key=lambda r: r["module"])}, indent=1), encoding="utf-8")
    print(f"exit {code}")
    return code


if __name__ == "__main__":
    sys.exit(main())
