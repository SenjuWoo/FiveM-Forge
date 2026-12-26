# Release

The one release path. The archive is `git archive` of the tagged tree, so every tracked file ships and nothing else does.

1. Bump `__version__` in `src/fivemforge/__init__.py`, write the `CHANGELOG.md` entry headed `## X.Y.Z - YYYY-MM-DD`, update the header of `QUALITY.md` and the first lines of `STATE.md`. Patch for fixes, minor when commands or behaviour change.
2. Refresh what ages: `fivemforge sync`, then the pins in `upstreams.json` that moved (each with its test run).
3. Local gate on the committed, unchanged tree, with every component set up: `python tests/run_tests.py --offline --report <file outside the repository>` and `python forge_mcp.py --check` both exit 0. The report holds the exit code, every failure in full and every skip with its reason; quote it, not a shortened log. Then once more with `FIVEM_FORGE_HOME` on a folder that holds only what CI sets up (`tools/sim`, `frameworks/{libs,esx,qbcore,qbox}`): a missing `@needs` shows there first.
4. Search the built archive for private words (`git archive HEAD | tar -xO | grep -iF -f <private words file>` finds nothing).
5. Before the tag, try what a stranger gets: unpack `git archive HEAD` into an empty folder with a space in its name, `python -m venv --without-pip .venv` in it as the installer does, and run `fivemforge.cmd --version`, `new`, `check` and `test` from another folder. (0.1.0 passed every test in the checkout and failed there.)
6. Local release: commit, then tag `vX.Y.Z`. Publishing needs the owner's word; then push `main`, wait for CI and CodeQL on that exact commit, check that Dependabot, code scanning and secret scanning have no open alerts, and only then push the tag. `.github/workflows/release.yml` builds the archive. A published tag never moves and a published file is never replaced; a mistake gets a new patch version.
7. After publishing, download the archive and check `SHA256SUMS`. Record commit, runs and digest in `STATE.md`.
8. Install on this PC under Windows PowerShell 5.1: `powershell -ExecutionPolicy Bypass -File Install.ps1 -SkipTests`. Then `fivemforge --version` prints X.Y.Z and `fivemforge doctor --full` shows every skill copy as `match`.

## What a push starts

A push to `main` or a pull request runs CI on Ubuntu and Windows with Python 3.10, 3.13 and 3.14, and CodeQL. A tag `v*` runs the release. On GitHub's machines these fetch the actions named in `.github/workflows/`, Python, and what `fivemforge setup sim libs esx qbcore qbox` names in `simbuild.py` and `frameworks.py`, each pinned to a commit or a checksum. The tests themselves run with `--offline`. `[skip ci]` in the last commit message of a push starts neither CI nor CodeQL; the weekly CodeQL and Dependabot runs stay.
