# Release

The one release path. The archive is `git archive` of the tagged tree, so every tracked file ships and nothing else does.

1. Bump `__version__` in `src/fivemforge/__init__.py`, write the `CHANGELOG.md` entry headed `## X.Y.Z - YYYY-MM-DD`, update the header of `QUALITY.md` and the first lines of `STATE.md`. Patch for fixes, minor when commands or behaviour change.
2. Refresh what ages: `fivemforge sync`, then the pins in `upstreams.json` that moved (each with its test run).
3. Local gate on the committed, unchanged tree, with every component set up: `python tests/run_tests.py --offline --report <file outside the repository>`, `python tests/quality.py --types` and `python forge_mcp.py --check` all exit 0. The report holds the exit code, every failure in full and every skip with its reason; quote it, not a shortened log. Then once more with `FIVEM_FORGE_HOME` on a folder that holds only what CI sets up (`tools/sim`, `frameworks/{libs,esx,qbcore,qbox}`): a missing `@needs` shows there first.
4. Search the built archive for private words (`git archive HEAD | tar -xO | grep -iF -f <private words file>` finds nothing).
5. Before the tag, try what a stranger gets: unpack `git archive HEAD` into an empty folder with a space in its name, run `Install.ps1 -Setup -NoPath` there (once with an empty PATH: it then brings Python, compiler and the rest itself), and run `fivemforge.cmd --version`, `new`, `check` and `test` from another folder. (0.1.0 passed every test in the checkout and failed there.)
6. Local release: commit, then tag `vX.Y.Z`. Publishing needs the owner's word; then push `main`, wait for CI and CodeQL on that exact commit, check that Dependabot, code scanning and secret scanning have no open alerts, and only then push the tag. `.github/workflows/release.yml` builds the archive; it refuses a commit without a green CI run. A published tag never moves and a published file is never replaced; a mistake gets a new patch version.
7. After publishing, download the archive and check `SHA256SUMS`. Record commit, runs and digest in `STATE.md`.
8. Install on this PC under Windows PowerShell 5.1: `powershell -ExecutionPolicy Bypass -File Install.ps1`. Then `fivemforge --version` prints X.Y.Z and `fivemforge doctor --full` shows every skill copy as `match`.

## What a push starts

A push to `main` or a pull request runs CodeQL and CI: the suite on Ubuntu (Python 3.12 to 3.15) and Windows (oldest and newest), the tests of the game files on Windows with the converter and the other tools, the installer on a machine without Python or compiler, the limits of the code, and the suite on macOS, which alone may fail. A tag `v*` runs the release. Every Monday `.github/workflows/upstreams.yml` writes what moved at the sources into its summary. On GitHub's machines these fetch the actions named in `.github/workflows/`, each pinned to a commit, Python, ruff and pyright, and what `fivemforge setup` names, each pinned to a commit or a checksum. The tests themselves run with `--offline`. `[skip ci]` in the last commit message of a push starts neither CI nor CodeQL; the weekly CodeQL and Dependabot runs stay.
