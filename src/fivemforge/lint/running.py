"""The rules of `check --run` and `boot --drive`: nothing is read here, drive.py reports what happened when the resource ran in the simulator."""
from . import rule

rule("RUN-ERROR", "error", "A script error when the resource is used", "The function stops at that line: what came before it stays done, what comes after never happens. "
     "Seen in the simulator, with the call that caused it.")
rule("RUN-SQL", "error", "A query the database refuses", "The server prints the error and the script goes on without an answer.")
rule("RUN-ENDLESS", "error", "A call that never ends", "A loop without a Wait stops the whole server or game until it is over. When a player decides how often it runs, he can stop the "
     "server for everybody.")
rule("RUN-SILENT", "warning", "A callback that does not answer", "Whoever asked waits: a page stays on its loading sign, a client script hangs in its await until the time runs out.")
rule("RUN-MONEY", "error", "A made-up value brings more than the proper one", "Every player can send any value with a small program. What this call then handed out was seen in the simulator.")
rule("RUN-FREE", "error", "Anybody gets something for nothing, as often as he likes", "The call was sent three times from the other end of the map by somebody without job or rights, and it paid "
     "each time.")
rule("RUN-THEIRS", "error", "A player can take something from another one", "The call of a stranger made another player poorer.")
rule("RUN-BROKE", "warning", "Money that is no number, or below zero", "NaN passes every comparison and stays in the database; a balance below zero is money the player spent without having it.")
rule("RUN-FOCUS", "warning", "A page that keeps the mouse", "Nothing the page can call gives the focus back, so the player can neither walk nor open the menu.")
rule("RUN-STUCK", "warning", "The player cannot go on", "After everything was closed the player is still frozen, invisible or in front of a black screen.")
rule("RUN-LOOPS", "warning", "Each use starts one more loop", "Loops without an end add up: after an evening the frame rate falls, and the same key does its work several times.")
rule("RUN-WARNING", "info", "A native that got something it cannot use", "The game does not complain: it returns 0, reads other numbers than were meant, or does nothing.")
rule("RUN-LEFT", "info", "Objects that stay after a stop", "After each restart they stand in the world twice.")
