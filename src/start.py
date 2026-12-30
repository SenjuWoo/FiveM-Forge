"""What the launchers run. `python -m` looks into the folder of the caller first, and before Python 3.11 nothing turns that off: a json.py in a
downloaded resource would run. A script started by its path brings only its own folder, and that holds nothing but the forge.

This file has to be readable for every Python 3, so that an old one can say what is wrong."""
import sys

if sys.version_info < (3, 12):
    import os
    for newer in ("python3.15", "python3.14", "python3.13", "python3.12"):
        for folder in os.environ.get("PATH", "").split(os.pathsep):
            if os.name != "nt" and os.path.isabs(folder) and os.access(os.path.join(folder, newer), os.X_OK):
                os.execv(os.path.join(folder, newer), [newer] + sys.argv)
    print('{"ok": false, "error": "Python %d.%d is too old", "fix": "FiveM-Forge needs Python 3.12 or newer: https://www.python.org/downloads/", "exit": 2}' % sys.version_info[:2])
    sys.exit(2)

if __name__ == "__main__":
    here = __file__.replace("\\", "/").rpartition("/")[0] or "."
    if sys.path[:1] != [here] and getattr(sys.flags, "safe_path", False):     # PYTHONSAFEPATH=1 on this PC: then not even this folder is there
        sys.path.insert(0, here)
    if __file__.replace("\\", "/").endswith("/fivemforge/_root/src/start.py"):      # in a wheel; last, so that no other package there wins
        sys.path.append(__file__.replace("\\", "/")[:-len("/fivemforge/_root/src/start.py")])
    if sys.argv[1:2] == ["--begin"]:
        from fivemforge.begin import main
        sys.exit(main(sys.argv[2:]))
    if sys.argv[1:2] == ["--one-call"]:
        from fivemforge.waiting import main
        sys.exit(main())
    from fivemforge.cli import main
    sys.exit(main())
