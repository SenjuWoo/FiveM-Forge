# Contributing

Ideas and mistakes: open an issue. Your own words are enough; the output of the command helps most. A security hole: see `SECURITY.md`.

## Change something

Python 3.12 or newer and git. There are no packages to install.

```
git clone https://github.com/SenjuWoo/FiveM-Forge
cd FiveM-Forge
./fivemforge setup sim libs esx qbcore qbox
python tests/run_tests.py
```

On Windows the first word is `fivemforge.cmd`. Tests that need a tool you do not have (Blender, the asset converter, a FiveM server) skip themselves and say which.

1. Read `docs/ARCHITECTURE.md`: where things are, and the one row for what you want to add. Most additions are one new file that is found by itself: a guide, a template, a route of `plan`, an error text, a rule, a table.
2. A repair starts with a test that fails.
3. `python tests/run_tests.py test_lint test_calls` runs the modules you name, `-k word` the tests with that word, `--slow 10` names the slowest.
4. `python tests/quality.py` holds the limits: 15 branches in a function, 500 lines in a file, ruff's rules. What was above them before stands in `tests/quality.json`, and that list only gets shorter: after you made something better, `--update` takes it out.
5. A pull request says what a user can do now that was not possible before, and how you checked it.

## What is not taken

- Files of the game, of paid resources, or of anybody who did not allow it. Tables of facts are fine when their source is named in the file and in `THIRD-PARTY.md`.
- Natives, events, exports or fields that nobody saw. Say where it stands; what you only heard is marked `reported`.
- A new dependency without a pin, a checksum, a row in `upstreams.json` and its licence. It has to stay optional.
- Names, addresses, keys and paths of real servers and people, also in tests.

What you contribute is under the MIT licence of this repository.
