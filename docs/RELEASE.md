# Release

The one release path. The archive is `git archive` of the tagged tree, so every tracked file ships and nothing else does.

1. Bump `__version__` in `src/fivemforge/__init__.py`, `version` in `.claude-plugin/plugin.json` (agents update their plugin only when it changes) and both versions in `server.json`, write the `CHANGELOG.md` entry headed `## X.Y.Z - YYYY-MM-DD`, update the header of `QUALITY.md` and the first lines of `STATE.md`. Patch for fixes, minor when commands or behaviour change.
2. Refresh what ages: `fivemforge sync`, then the pins in `upstreams.json` that moved (each with its test run).
3. Local gate on the committed, unchanged tree, with every component set up: `python tests/run_tests.py --offline --report <file outside the repository>`, `python tests/quality.py --types` and `python forge_mcp.py --check` all exit 0. The report holds the exit code, every failure in full and every skip with its reason; quote it, not a shortened log. While you work run only the modules that a change touches; the whole suite runs once, on the tree that is released, and may run while CI does: push when the touched modules and the limits are green, tag when both are. What CI sets up is less than what is here, so a missing `@needs` shows there: that is why the tag waits for it. (2.4.0 passed here and failed in CI, because another program had its own `texconv` on the PATH.)
4. Search the built archive for private words (`git archive HEAD | tar -xO | grep -aiwF -f <private words file>` finds nothing; without `-w` a short name is found inside ordinary words).
5. Before the tag, try what a stranger gets: unpack `git archive HEAD` into an empty folder with a space in its name, run `Install.ps1 -Setup -NoPath` there (once with an empty PATH: it then brings Python, compiler and the rest itself), and run `fivemforge.cmd --version`, `new`, `check` and `test` from another folder. (0.1.0 passed every test in the checkout and failed there.)
6. Local release: commit, then tag `vX.Y.Z`. Publishing needs the owner's word; then push `main`, wait for CI and CodeQL on that exact commit, check that Dependabot, code scanning and secret scanning have no open alerts, and only then push the tag. `.github/workflows/release.yml` builds the archive; it refuses a commit without a green CI run. A published tag never moves and a published file is never replaced; a mistake gets a new patch version.
7. After publishing, download the archive and check `SHA256SUMS`. Record commit, runs and digest in `STATE.md`.
8. Install on this PC under Windows PowerShell 5.1: `powershell -ExecutionPolicy Bypass -File Install.ps1`. Then `fivemforge --version` prints X.Y.Z and `fivemforge doctor --full` shows every skill copy as `match`.

## PyPI and the MCP registry

Prepared, never done yet; both are steps for the owner, after the release is public:

- Once: on pypi.org, under Publishing, add a pending trusted publisher: project `fivem-forge`, owner `SenjuWoo`, repository `FiveM-Forge`, workflow file `.github/workflows/publish.yml` (its name alone), environment `pypi`. No token is needed or stored.
- Before it, on this PC: `uv build`, install the wheel into an empty environment, and there `fivemforge setup sim libs qbox`, `new shop tuner`, `test tuner` and `fivem-forge mcp --check`. `setup.py` brings `native/`, `dotnet/`, the skill and the MCP server into the wheel as `fivemforge/_root`.
- Then on GitHub: Actions, Publish, Run workflow, with the tag. It builds, tries the wheel as a stranger, puts it on PyPI and then `server.json` into the MCP registry (`io.github.SenjuWoo/fivem-forge`, proven by the `mcp-name` line of the README).
- After that `uvx fivem-forge plan "a shop"` works without a download, and hosts that know the registry start `uvx fivem-forge mcp`. Only then write that into the README.

A version on PyPI can never be replaced: a mistake needs a new one.

## What a push starts

A push to `main` or a pull request runs CodeQL and CI: the suite on Ubuntu (Python 3.12 to 3.15) and Windows (oldest and newest), the tests of the game files on Windows with the converter and the other tools, the installer on a machine without Python or compiler, and the limits of the code. The suite on macOS is a workflow of its own: a release does not wait for it, because GitHub sometimes has no Mac to give; a failure is repaired like any other. A tag `v*` runs the release. Every Monday `.github/workflows/upstreams.yml` writes what moved at the sources into its summary. On GitHub's machines these fetch the actions named in `.github/workflows/`, each pinned to a commit, Python, ruff and pyright, and what `fivemforge setup` names, each pinned to a commit or a checksum. The tests themselves run with `--offline`. `[skip ci]` in the last commit message of a push starts neither CI nor CodeQL; the weekly CodeQL and Dependabot runs stay.
