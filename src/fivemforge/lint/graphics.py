"""Graphics rules: visualsettings reload loops and uncleaned timecycle/postfx modifiers."""
from __future__ import annotations

from .. import luaparse as lp
from . import checker, rule

rule(
    "VISUAL-SETTING-LOOP",
    "error",
    "SetVisualSettingFloat is called inside a loop",
    "Every call updates an override map and reloads and re-sorts all of visualsettings.dat (VisualSettingsNatives.cpp). "
    "Call it once on startup and let FiveM revert it automatically when the resource stops.",
)
rule(
    "TIMECYCLE-LEAK",
    "warning",
    "A timecycle or looping post-FX modifier is set without any clear/stop call in the resource",
    "Modifiers survive restarts and player state changes until cleared, leaving screens tinted or blurred after stop.",
)

rule(
    "TIMECYCLE-MOON",
    "warning",
    "SetExtraTimecycleModifierStrength changes the phase of the moon",
    "It is an old name of EnableMoonCycleOverride (0x2C328AF17210F009). The extra timecycle slot has no strength.",
)

SET_TC = ("SetTimecycleModifier", "SetTransitionTimecycleModifier")
SET_EXTRA_TC = ("SetExtraTimecycleModifier",)
CLEAR_TC = ("ClearTimecycleModifier", "PopTimecycleModifier")
CLEAR_EXTRA_TC = ("ClearExtraTimecycleModifier",)


def _in_loop(node) -> bool:
    cur = node.up
    while cur is not None:
        if cur.k in ("While", "Repeat", "NumFor", "GenFor"):
            return True
        if cur.k == "Func":
            return False
        cur = cur.up
    return False


@checker
def graphics_rules(ctx):
    client = [f for f in ctx.lua if "client" in f.sides and f.tree]
    if not client:
        return
    called: set[str] = set()
    first_tc: tuple[str, str, int] | None = None
    first_extra: tuple[str, str, int] | None = None
    first_fx: tuple[str, str, int] | None = None

    for f in client:
        for c in f.calls():
            name = lp.callee(c)
            if not name:
                continue
            if name == "SetTimecycleModifier" and c.args and c.args[0].k == "Str" and c.args[0].value in ("", "default"):
                called.add("ClearTimecycleModifier")  # the other way to take a modifier off
                continue
            called.add(name)
            if name == "SetExtraTimecycleModifierStrength":
                ctx.report("TIMECYCLE-MOON", f.rel, c.line, "this is EnableMoonCycleOverride under its old name: it sets the moon phase, not a strength",
                           "remove it; put gentler values into the modifier, or use SetTimecycleModifier with SetTimecycleModifierStrength")
            if name == "SetVisualSettingFloat" and _in_loop(c):
                # Allow one-shot startup parsing of visualsettings.dat lines inside a `for` loop
                cur = c.up
                in_frame_loop = False
                while cur is not None and cur.k != "Func":
                    if cur.k in ("While", "Repeat"):
                        in_frame_loop = True
                        break
                    cur = cur.up
                if in_frame_loop:
                    ctx.report(
                        "VISUAL-SETTING-LOOP",
                        f.rel,
                        c.line,
                        "SetVisualSettingFloat inside a while/repeat loop reloads visualsettings.dat every iteration",
                        "apply visualsettings overrides once on startup (e.g. a single pass over LoadResourceFile)",
                    )
            if name in SET_TC and first_tc is None:
                first_tc = (name, f.rel, c.line)
            if name in SET_EXTRA_TC and first_extra is None:
                first_extra = (name, f.rel, c.line)
            if name == "AnimpostfxPlay" and first_fx is None:
                # 3rd argument true => looped postfx that stays active until stopped
                if len(c.args) >= 3 and c.args[2].k == "True":
                    first_fx = (name, f.rel, c.line)

    if first_tc and not any(c in called for c in CLEAR_TC):
        name, rel, line = first_tc
        ctx.report(
            "TIMECYCLE-LEAK",
            rel,
            line,
            f"{name} is called without ClearTimecycleModifier or PopTimecycleModifier anywhere in this resource",
            "clear it in onResourceStop when name == GetCurrentResourceName()",
        )
    if first_extra and not any(c in called for c in CLEAR_EXTRA_TC):
        name, rel, line = first_extra
        ctx.report(
            "TIMECYCLE-LEAK",
            rel,
            line,
            f"{name} is called without ClearExtraTimecycleModifier anywhere in this resource",
            "clear it in onResourceStop when name == GetCurrentResourceName()",
        )
    if first_fx and not any(c in called for c in ("AnimpostfxStop", "AnimpostfxStopAll", "AnimpostfxStopAndDoUnk")):
        name, rel, line = first_fx
        ctx.report(
            "TIMECYCLE-LEAK",
            rel,
            line,
            "looping AnimpostfxPlay(..., true) has no matching AnimpostfxStop/AnimpostfxStopAll",
            "stop the effect when the state ends and on onResourceStop",
        )
