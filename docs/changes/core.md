# core

**Install**
- One double-click on an empty PC: `START-HERE.bat` asks what you want to make, says how big it is and brings Python, the C++ compiler, .NET and Blender itself. `sh start-here.sh` on Linux and macOS. Nothing goes into the system.
- `setup` has three packs: `scripts` (the default), `assets`, `everything`. `setup --list` says how many megabytes are missing. Setup no longer needs a compiler on the PC.
- `doctor --fix` repairs: missing and broken tools, a forge that was moved, old agent skills.
- Claude Code and Codex take the repository as a plugin: `claude plugin marketplace add SenjuWoo/FiveM-Forge`, `claude plugin install fivem-forge@senjuwoo`.
- New: `install`, `uninstall`, `clean` (says what takes how much; deletes only with `--yes`).
- Guide `forge`; `plan` knows installing, repairing, updating, freeing space and connecting an assistant, also in German and Spanish.

**Commands**
- `plan` answers in about 0.15 s and `guide` in about 0.1 s (before: 1.0 and 0.6): only the module of the command is loaded.
- `fivemforge capabilities <command> <action>` shows only what belongs to this action. An option of another action is refused instead of ignored.
- A mistyped command, action or option is answered with the right line, filled in and ready to copy.
- Options between names work on Python 3.13 and newer. Oldest version: Python 3.12.

**MCP server 2.0.0**
- A warm process waits for each call: small calls answer in 0.04 to 0.2 s. Four run side by side.
- An answer comes once, as text. `isError` stands only for real failures, not for findings.
- A cancelled call stops with everything it started. Long calls report progress. Protocol 2026-07-28 and older.

**Safety**
- Unpacking an archive can no longer write outside its folder on Windows; names with drives, streams and devices are refused, size and number of files have limits.
- Every download has a checksum or a pinned commit, and goes on where it broke off.
- `server sync --all` looks without moving its bookmark: before, a dry run lost the owner's change.
- `SECURITY.md` says what the forge does on a PC and how to report a hole.

**For contributors**
- `CONTRIBUTING.md`, a template for pull requests, `tests/quality.py`: ruff, pyright, at most 15 branches in a function and 500 lines in a file. What is above stands in a list that only gets shorter.
- CI also runs the asset tests, the installer on an empty PC, Python 3.12 to 3.15 and macOS. Actions are pinned to commits; a release needs a green run of its commit.
- `run_tests.py --slow N`, `--needs rage`; long modules first; tests of pages share one browser.

**Other than before**
- `setup` without a name brings the frameworks, the browser and the tables of the game too.
- Commands that ignored a foreign option now stop with exit 2 and the right line.
