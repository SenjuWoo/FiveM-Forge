"""What a finding does to the server, and how sure the check is of it: what to repair first."""
from __future__ import annotations

from collections import Counter
from fnmatch import fnmatchcase

CLASSES = ("stops", "exploit", "breaks", "slow", "tidy")
WORDS = {"stops": "stop{s} it from working", "exploit": "can be exploited", "breaks": "go{es} wrong now and then", "slow": "cost{s} speed", "tidy": "{is} polish"}

STOPS = """SYNTAX MANIFEST-BROKEN MANIFEST-VERSION MANIFEST-VALUE MANIFEST-FILE MANIFEST-PLURAL MANIFEST-CASE MANIFEST-KEY MANIFEST-GLOB MANIFEST-SCRIPT-TYPE
MANIFEST-DATA-* UNKNOWN-GLOBAL LATE-GLOBAL FW-MISSING FW-FOREIGN FW-COLON FW-SIDE FW-OLD FW-IMPORT-LATE FW-ORDER GONE NATIVE-SIDE NATIVE-ENHANCED SANDBOX REQUIRE
EXPORT-DOT EXPORT-SIDE LOCALS-200 LOOP-NO-WAIT KIND-* VECTOR-* FORMAT-* TEXT-FUNCTION NO-RESULT EVENT-TARGET EVENT-SIDE EVENT-UNREGISTERED EVENT-UNHANDLED
SQL-NAME SQL-PARAMS LOAD-* CONFIG-SIDE CONFIG-NAME CALLED-NOT-GIVEN SELF-RESTART NUI-BROKEN NUI-NO-PAGE NUI-FILE NUI-HTTP NUI-BASE DEPENDENCY LATE-ANSWER
SOURCE-TOP DEFER-OPEN CFG-RESOURCE CFG-DEPENDENCY CFG-VALUE CFG-ORDER CFG-BUILD MIGRATION-* INDEX-ZERO CRON ENH-BUILDER ENH-MONO RUN-ERROR RUN-SQL""".split()
EXPLOIT = """CLIENT-* REWARD-* SHOP-* STASH-* PAY-UNCHECKED PAID-NOTHING TAKE-HALF SECRET SECRET-* GUARD-INVERTED EVENT-INTERNAL STATE-TRUST SQL-CONCAT ADVISORY
IDENTIFIERS-SENT NAME-RIGHT CFG-SECRET* CFG-GRANT CFG-OPEN CFG-DEV HOOK-* NUI-HTML RACE CRAFT-ZERO SERVER-FILE-SHIPPED
RUN-MONEY RUN-FREE RUN-THEIRS RUN-BROKE RUN-ENDLESS""".split()
SLOW = """PERF-* SLOW-FRAME SERVER-FRAME-LOOP CLIENT-IDLE-LOOP NET-EVENT-IN-LOOP QUERY-LOOP BROADCAST NUI-SPAM STREAM-SIZE *-HEAVY THREAD-PILE HANDLER-PILE
VISUAL-SETTING-LOOP CLOTH-TEXTURE STREAM-TEXTURE MAP-SIZE WEAPON-HEAVY VEHICLE-HEAVY RUN-LOOPS""".split()
NOT = {"CLIENT-IDLE-LOOP": "slow", "SECRET-IN-SOURCE": "tidy", "CLIENT-CART": "breaks", "CLIENT-SAVED": "exploit"}

# Read by hand on 52 public and 92 other resources: these rules follow a value over several functions and are wrong more often than the others.
MEDIUM = """CLIENT-AMOUNT CLIENT-KEY CLIENT-SPOT CLIENT-SAVED CLIENT-ROW CLIENT-CART REWARD-UNLIMITED REWARD-OPEN WAIT-TWICE RACE STATE-TRUST SHOP-ANYWHERE STASH-*
PAID-NOTHING CLEANUP OLD-PED PLAYER-NIL NO-RESULT LATE-ANSWER THREAD-PILE HANDLER-PILE NUI-NAME NUI-ACTION EVENT-NEVER CONFIG-NAME OX-DELAY KIND-COMPARE
MANIFEST-GLOB LOAD-TIMEOUT EVENT-ARGS SCRIPT-UNUSED EXPORT-NIL""".split()


def _in(rule: str, names: list[str]) -> bool:
    return any(fnmatchcase(rule, n) for n in names)


def why(finding: dict) -> str:
    rule = finding["rule"]
    if finding["level"] == "info":
        return "slow" if _in(rule, SLOW) else "tidy"
    if rule in NOT:
        return NOT[rule]
    if _in(rule, EXPLOIT):
        return "exploit"
    if _in(rule, SLOW):
        return "slow"
    return "stops" if _in(rule, STOPS) and finding["level"] == "error" else "breaks"


def sure(finding: dict) -> str:
    if finding.get("proven"):
        return "seen"
    if finding["rule"].startswith("RUN-"):
        return "medium"  # it happened, but with a value the forge had to guess
    return "medium" if _in(finding["rule"], MEDIUM) else "high"


def judge(findings: list[dict]) -> list[dict]:
    """The findings with `why` and `sure`, the first to repair first."""
    for f in findings:
        f["why"], f["sure"] = why(f), sure(f)
    level = {"error": 0, "warning": 1, "info": 2}
    trust = {"seen": 0, "high": 1, "medium": 2}
    return sorted(findings, key=lambda f: (CLASSES.index(f["why"]), level[f["level"]], f["rule"] != "SYNTAX", trust[f["sure"]], f["resource"], f["file"], f["line"], f["rule"]))


def in_words(findings: list[dict]) -> str:
    """'3 things stop it from working, 2 can be exploited, 14 more are polish'"""
    n = Counter(f["why"] for f in findings)
    if not n:
        return "nothing to repair"
    parts = []
    for name in CLASSES:
        if n[name]:
            one = n[name] == 1
            verb = WORDS[name].format(s="s" if one else "", es="es" if one else "", **{"is": "is" if one else "are"})
            parts.append(f"{n[name]} {('thing' + 's' * (not one) + ' ') if not parts else ''}{verb}")
    return ", ".join(parts)
