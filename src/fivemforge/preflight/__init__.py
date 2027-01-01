"""Between "changed" and "uploaded": does a change need a test, which one, a server on this PC for it, and a note of what came out.

    what.py     which test a change needs, by the files that changed
    notes.py    what was proven, for exactly these bytes
    room.py     the test server: small, apart from everything live, reused
    steps.py    look, run, start, read

Mostly wiring: check, test, boot, real, ui, db, server devcopy, probe and the logs do the work. live/forge-preflight/ is the part in the game.
"""
