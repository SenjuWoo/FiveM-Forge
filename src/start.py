"""What the launchers run. `python -m` looks into the folder of the caller first, and before Python 3.11 nothing turns that off: a json.py in a
downloaded resource would run. A script started by its path brings only its own folder, and that holds nothing but the forge."""
import sys

from fivemforge.cli import main

if __name__ == "__main__":
    sys.exit(main())
