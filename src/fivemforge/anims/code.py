"""Finds an animation for what someone wants to see, and the client code that plays and ends it properly."""
from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path

from .. import data, guides
from ..util import KNOWLEDGE, ForgeError, load_json
from . import ycd

LOOP, HOLD, UPPER, WALK = 1, 2, 16, 32
BONES = {"right": 28422, "left": 60309}


@lru_cache(None)
def actions() -> list[dict]:
    return load_json(KNOWLEDGE / "data" / "anim_actions.json")["actions"]


def _root(word: str) -> str:
    """cuffing, cuffed and cuffs are one word here."""
    for end in ("ing", "ed", "er", "e"):
        if word.endswith(end) and len(word) - len(end) >= 3:
            word = word[:-len(end)]
            break
    return word[:-1] if len(word) > 3 and word[-1] == word[-2] and word[-1] not in "fls" else word


def flag_text(flag: int) -> str:
    what = "loops" if flag & LOOP else "stays in the last pose" if flag & HOLD else "plays once"
    return f"{what}, upper body only while the ped walks" if flag & WALK else f"{what}, whole body, the ped cannot walk"


@lru_cache(1)
def _table():
    return data.table("anims")


def _game() -> dict[str, list[str]]:
    """All dictionaries of the game with their clips, or nothing when the list cannot be had."""
    try:
        table = _table()
    except ForgeError:
        return {}
    return {row[0]: list(row[1]) for row in table.rows} if table else {}


def _nice(clips: list[str], words: set) -> str:
    """The clip most likely meant: named like the words, then the middle of an action rather than its start, end or face."""
    def rank(c: str) -> tuple:
        low = c.lower()
        side = re.search(r"facial|_fp$|enter|exit|intro|outro|_cam|react", low)
        return -sum(w in low for w in words), bool(side), not re.search(r"loop|base|idle", low), c
    return min(clips, key=rank)


def _own(path: Path, name: list[str]) -> dict:
    if not path.is_file():
        raise ForgeError(f"no such file: {path}", "give a .ycd, or words for an animation of the game")
    clips = {c.name: c for c in ycd.read(path)}
    clip = next((c for c in clips if not name or c.lower() == name[0].lower()), None)
    if not clip:
        raise ForgeError(f"{path.name} has no clip {name[0] if name else ''}".rstrip(), f"clips: {', '.join(list(clips)[:20])}")
    first, last = clips[clip].pose(0), clips[clip].pose(clips[clip].seconds)
    loops = all(ycd.error(q, last[k]) < 8 for k, q in first.items() if k[1] == ycd.ROTATION and k in last)
    return {"dict": path.name.split(".")[0], "clip": clip, "seconds": round(clips[clip].seconds, 2), "flag": LOOP if loops else 0,
            "others": [f"{path.as_posix()} {c}" for c in clips if c != clip][:12]}


def find(words: list[str]) -> dict:
    """{"dict", "clip", "flag", ...} for words, or for a dictionary and a clip given by name; "others" lists what else fits."""
    asked = {_root(w) for w in guides.words(" ".join(words))}
    if words[0].lower().endswith(".ycd"):
        return _own(Path(words[0]), words[1:])
    game = _game()
    lower = {d.lower(): d for d in game}
    exact = lower.get(words[0].lower())
    if exact:
        clips = game[exact]
        clip = next((c for c in clips if len(words) > 1 and c.lower() == words[1].lower()), None)
        if len(words) > 1 and not clip:
            raise ForgeError(f"{exact} has no clip {words[1]}", f"clips: {', '.join(clips[:20])}", next=f"fivemforge anim play {exact} {clips[0]}")
        clip = clip or _nice(clips, set())
        known = next((a for a in actions() if a["dict"] == exact and a["clip"] == clip), {})
        return {"dict": exact, "clip": clip, "flag": LOOP, **{k: v for k, v in known.items() if k != "for"}, "others": [f"{exact} {c}" for c in clips if c != clip][:12]}

    ranked = []
    for n, a in enumerate(actions()):
        have = {_root(w) for w in guides.words(a["for"])}
        hits = len(asked & have)
        if hits:
            ranked.append((-hits, len(have) - hits, n, a))
    ranked.sort(key=lambda r: r[:3])
    good = [a for hits, *_, a in ranked if -hits == -ranked[0][0]]
    more = []
    if game:
        _, rows, partial = data.search(_table(), " ".join(words))
        if not partial:
            more = [(row[0], _nice(list(row[1]), asked)) for row in rows[:40]]
    if not good and not more:
        raise ForgeError(f"no animation for {' '.join(words)!r}" + ("" if game else "; the list of the game is not here yet"),
                         "try one plain word (sit, lean, phone, dance), or part of a dictionary name", next="fivemforge anim list")
    # Our own table wins unless it knows only some of the words and the game's names have all of them.
    if good and (-ranked[0][0] >= len(asked) or not more):
        best = {k: v for k, v in good[0].items() if k != "for"}
    else:
        best = {"dict": more[0][0], "clip": more[0][1], "flag": LOOP}
    others = [f"{a['dict']} {a['clip']}" for a in good] + [f"{d} {c}" for d, c in more]
    return {**best, "others": [o for o in dict.fromkeys(others) if o != f"{best['dict']} {best['clip']}"][:8]}


# ---- client code -----------------------------------------------------------------------------------------------------------

PROP = '''
local prop ---@type integer?

local function hold(ped)
    RequestModel(PROP)
    if not await(function() return HasModelLoaded(PROP) end) or not playing then return end
    local at = GetEntityCoords(ped)
    prop = CreateObject(PROP, at.x, at.y, at.z, true, false, false) -- true: other players see it too
    SetModelAsNoLongerNeeded(PROP)
    AttachEntityToEntity(prop, ped, GetPedBoneIndex(ped, BONE), 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, true, true, false, true, 1, true)
end
'''


def lua(found: dict) -> str:
    flag, prop = found["flag"], found.get("prop")
    head = [f"local DICT <const>, CLIP <const> = '{found['dict']}', '{found['clip']}'", f"local FLAG <const> = {flag} -- {flag_text(flag)}"]
    if prop:
        head.append(f"local PROP <const>, BONE <const> = `{prop}`, {found['bone']} -- the {'right' if found['bone'] == BONES['right'] else 'left'} hand's prop bone")
    drop = "\n    if prop then DeleteEntity(prop) end\n    prop = nil" if prop else ""
    take = "\n    hold(ped)" if prop else ""
    return f'''-- client
{chr(10).join(head)}
local playing = false

---Waits until ready() is true, five seconds at most.
local function await(ready)
    local till = GetGameTimer() + 5000
    while not ready() do
        if GetGameTimer() > till then return false end
        Wait(0)
    end
    return true
end
{PROP if prop else ""}
local function stop()
    if not playing then return end
    playing = false
    StopAnimTask(PlayerPedId(), DICT, CLIP, 4.0){drop}
end

local function play()
    local ped = PlayerPedId()
    if playing or IsPedInAnyVehicle(ped, false) or IsPedDeadOrDying(ped, true) then return end
    if not DoesAnimDictExist(DICT) then return print('no such animation: ' .. DICT) end

    playing = true
    RequestAnimDict(DICT)
    if not await(function() return HasAnimDictLoaded(DICT) end) or not playing then
        playing = false
        return
    end{take}
{"    if not playing then return end" + chr(10) if prop else ""}    TaskPlayAnim(ped, DICT, CLIP, 4.0, 4.0, -1, FLAG, 0.0, false, false, false)
    RemoveAnimDict(DICT) -- the task keeps what it needs; without this it stays in memory for good

    CreateThread(function()
        Wait(500) -- the task starts a moment later
        -- Ends with the clip, and when something else takes over: a fall, a hit, a vehicle, another script.
        while playing and IsEntityPlayingAnim(PlayerPedId(), DICT, CLIP, 3) do Wait(250) end
        stop()
    end)
end

RegisterCommand('emote', function() if playing then stop() else play() end end, false)

AddEventHandler('onResourceStop', function(resource)
    if resource == GetCurrentResourceName() then stop() end
end)
'''


MENUS = {"rpemotes": "in a resource of your own, as a shared_script: exports['rpemotes-reborn']:AddEmotes(<this>) on client and server; fivemforge new emotes --set format=rpemotes makes that resource",
         "dpemotes": "in Client/AnimationList.lua of dpemotes; it has no export for this, and no update since 2024"}


def entry(found: dict, menu: str, partner: dict | None) -> str:
    """The animation as a line of an emote menu's list. rpemotes takes the flag itself, dpemotes names it."""
    flag = found["flag"]
    if menu == "rpemotes":
        options = [f"onFootFlag = {flag}"]
    elif flag & WALK:
        options = ["EmoteLoop = true, EmoteMoving = true"] if flag & LOOP else ["EmoteStuck = true"] if flag & HOLD else ["EmoteMoving = true"]
    else:
        options = ["EmoteLoop = true"] if flag & LOOP else ["EmoteMoving = false"]
    kind, second = "Emotes", ""
    if found.get("prop"):
        kind = "PropEmotes"
        options.append(f"Prop = '{found['prop']}', PropBone = {found['bone']}, PropPlacement = {{ 0.0, 0.0, 0.0, 0.0, 0.0, 0.0 }}")
    rows = []
    if partner:
        kind, second = "Shared", ", 'my_emote_2'"
        rows.append(f"        ['my_emote_2'] = {{ '{partner['dict']}', '{partner['clip']}', 'My emote 2', 'my_emote', AnimationOptions = {{ {', '.join(options)} }} }},")
        options.append(f"SyncOffsetFront = {partner['front']}, SyncOffsetSide = {partner['right']}")
    rows.insert(0, f"        ['my_emote'] = {{ '{found['dict']}', '{found['clip']}', 'My emote'{second}, AnimationOptions = {{ {', '.join(options)} }} }},")
    if menu == "dpemotes":
        return f"DP.{kind} = {{ -- the table is there already: add the lines to it\n" + "\n".join(r[4:] for r in rows) + "\n}"
    return f"{{\n    {kind} = {{\n" + "\n".join(rows) + "\n    },\n}"


def scenario_lua(name: str) -> str:
    return f"TaskStartScenarioInPlace(PlayerPedId(), '{name}', 0, true) -- brings its own prop; ClearPedTasks(PlayerPedId()) ends it"
