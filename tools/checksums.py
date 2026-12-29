"""Writes src/fivemforge/knowledge/checksums.json: one hash per repository the forge fetches at a commit.

    python tools/checksums.py           fetch what has no hash yet, drop what is no longer pinned
    python tools/checksums.py --all     fetch everything again and say what differs from the file

Run it after a commit changed in simbuild.SOURCES, frameworks.SETS, rage.CODEWALKER or editor.ADDON; tests/test_net.py notices when it was forgotten.
"""
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from fivemforge import editor, frameworks, net, rage, simbuild  # noqa: E402
from fivemforge.util import load_json, save_json  # noqa: E402


def pinned() -> list[str]:
    rows = {f"{repo}@{commit}" for repo, commit in (*simbuild.SOURCES.values(), rage.CODEWALKER, editor.ADDON)}
    rows |= {f"{pin[1]}@{pin[2]}" for one in frameworks.SETS.values() for pin in one["parts"].values() if pin[0] == "git"}
    return sorted(rows)


def one(row: str) -> tuple[str, str]:
    repo, _, commit = row.partition("@")
    with tempfile.TemporaryDirectory(prefix="forge-") as td:
        arc = Path(td) / "src.tar.gz"
        net.download(f"https://codeload.github.com/{repo}/tar.gz/{commit}", arc)
        if net.commit_of(arc) != commit:
            raise SystemExit(f"{repo} answered with another commit")
        return row, net.content_hash(arc)


def main() -> int:
    table = load_json(net.CHECKSUMS)
    old = table["contents"]
    want = pinned()
    with ThreadPoolExecutor(6) as pool:
        got = dict(pool.map(one, [r for r in want if "--all" in sys.argv or r not in old]))
    changed = sorted(r for r in got if old.get(r, got[r]) != got[r])
    table["contents"] = {r: got.get(r) or old[r] for r in want}
    save_json(net.CHECKSUMS, table, indent=1)
    print(f"{len(got)} fetched, {len(want)} pinned" + "".join(f"\nCHANGED {r}" for r in changed))
    return 1 if changed else 0


if __name__ == "__main__":
    sys.exit(main())
