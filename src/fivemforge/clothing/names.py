"""Slots and file names of streamed ped clothing.

<ped>_<collection>^jbib_003_u.ydd            a component model (_r: shows the player's own skin)
<ped>_<collection>^jbib_003_u_1.ydd          its alternate model 1 (first person sleeves, hair under a mask)
<ped>_<collection>^jbib_diff_003_a_uni.ytd   texture a of drawable 3 (_whi when the model is _r)
<ped>_p_<collection>^p_head_003.ydd          a prop, its texture <ped>_p_<collection>^p_head_diff_003_a.ytd
<ped>^jbib_003_u.ydd                         without a collection: replaces an item of the base game
"""

from __future__ import annotations

import re
from dataclasses import dataclass

COMPONENTS = ["head", "berd", "hair", "uppr", "lowr", "hand", "feet", "teef", "accs", "task", "decl", "jbib"]
PROPS = [
    "p_head",
    "p_eyes",
    "p_ears",
    "p_mouth",
    "p_lhand",
    "p_rhand",
    "p_lwrist",
    "p_rwrist",
    "p_hip",
    "p_lfoot",
    "p_rfoot",
    "ph_l_hand",
    "ph_r_hand",
]
ANCHORS = [
    "HEAD",
    "EYES",
    "EARS",
    "MOUTH",
    "LEFT_HAND",
    "RIGHT_HAND",
    "LEFT_WRIST",
    "RIGHT_WRIST",
    "HIP",
    "LEFT_FOOT",
    "RIGHT_FOOT",
    "PH_L_HAND",
    "PH_R_HAND",
]
SLOTS = COMPONENTS + PROPS
LABELS = dict(
    zip(
        SLOTS,
        [
            "face",
            "masks",
            "hair",
            "arms, torso and gloves",
            "trousers",
            "bags and parachutes",
            "shoes",
            "chains and scarves",
            "undershirts",
            "vests and armour",
            "decals and badges",
            "tops and jackets",
            "hats and helmets",
            "glasses",
            "earrings",
            "mouth items",
            "left hand",
            "right hand",
            "watches",
            "bracelets",
            "hip",
            "left foot",
            "right foot",
            "left hand holder",
            "right hand holder",
        ],
    )
)
WORDS = {
    "head": "face heads",
    "berd": "mask masks beard",
    "hair": "hairs hairstyle hairstyles",
    "uppr": "arms torso torsos gloves glove body upper",
    "lowr": "pants trousers legs leg jeans shorts skirt skirts lower bottoms panties",
    "hand": "bag bags backpack backpacks parachute parachutes",
    "feet": "shoes shoe boots boot heels sneakers",
    "teef": "accessory accessories chain chains scarf scarves tie ties necklace necklaces teeth",
    "accs": "undershirt undershirts tshirt tshirts bra bras",
    "task": "vest vests armor armour kevlar bodyarmor",
    "decl": "decal decals badge badges",
    "jbib": "top tops shirt shirts jacket jackets hoodie hoodies dress dresses coat coats",
    "p_head": "hat hats helmet helmets cap caps",
    "p_eyes": "glasses sunglasses eyewear",
    "p_ears": "earring earrings ears earpiece",
    "p_lwrist": "watch watches",
    "p_rwrist": "bracelet bracelets",
    "p_hip": "hip",
    "p_mouth": "mouth",
}
WORD = {w: slot for slot, words in WORDS.items() for w in words.split()}
PEDS = {"m": "mp_m_freemode_01", "f": "mp_f_freemode_01"}
PED_WORD = {
    "male": "m",
    "m": "m",
    "men": "m",
    "man": "m",
    "mp_m_freemode_01": "m",
    "female": "f",
    "f": "f",
    "women": "f",
    "woman": "f",
    "mp_f_freemode_01": "f",
}
RACES = ["uni", "whi", "bla", "chi", "lat", "ara", "bal", "jam", "kor", "ita", "pak"]
IMAGES = {".png", ".dds", ".tga", ".jpg", ".jpeg", ".bmp"}
LETTERS = "abcdefghijklmnopqrstuvwxyz"

_SLOT = "|".join(SLOTS)
_MODEL = re.compile(rf"(?P<slot>{_SLOT})_(?P<num>\d{{3}})(?:_(?P<race>[ur]))?(?:_(?P<alt>\d{{1,2}}))?", re.IGNORECASE)
_TEXTURE = re.compile(rf"(?P<slot>{_SLOT})_diff_(?P<num>\d{{3}})_(?P<letter>[a-z])(?:_(?P<race>{'|'.join(RACES)}))?", re.IGNORECASE)
_PED = re.compile(r"(?P<ped>mp_[mf]_freemode_01)(?:_(?P<rest>.+))?", re.IGNORECASE)


@dataclass(frozen=True)
class Name:
    """A parsed file name. `owner` is the part before ^ (lower case), empty for a loose file."""

    owner: str
    kind: str  # "model" | "texture"
    slot: str
    number: int
    raced: bool | None  # None: the name does not say
    alternate: int  # models: 0 for the item itself
    letter: str  # textures
    race: str  # textures: uni, whi ..., "" for props


def parse(stem: str) -> Name | None:
    owner, _, item = stem.rpartition("^")
    m = _MODEL.fullmatch(item)
    if m:
        race = (m["race"] or "").lower()
        return Name(owner.lower(), "model", m["slot"].lower(), int(m["num"]), race == "r" if race else None, int(m["alt"] or 0), "", "")
    m = _TEXTURE.fullmatch(item)
    if m:
        race = (m["race"] or "").lower()
        return Name(owner.lower(), "texture", m["slot"].lower(), int(m["num"]), race != "uni" if race else None, 0, m["letter"].lower(), race)
    return None


def is_prop(slot: str) -> bool:
    return slot in PROPS


def slot_id(slot: str) -> int:
    return PROPS.index(slot) if is_prop(slot) else COMPONENTS.index(slot)


def find_slot(word: str) -> str | None:
    """'jbib', '11_jbib', 'tops', 'Red Hats' -> the slot."""
    word = word.lower().strip()
    for w in (word, *reversed(re.split(r"[\s\-.]+|(?<=\d)_|_(?=\d)", word)), *reversed(re.split(r"[^a-z]+", word))):
        if w in SLOTS or w in WORD:
            return w if w in SLOTS else WORD[w]
    return None


def split_owner(owner: str) -> tuple[str, str, bool]:
    """'mp_m_freemode_01_p_pack_m' -> (ped, collection, is a prop owner). An unknown ped comes back whole."""
    m = _PED.fullmatch(owner)
    if not m:
        return owner, "", False
    rest = m["rest"] or ""
    prop = rest == "p" or rest.startswith("p_")
    return m["ped"].lower(), rest[2:] if prop else rest, prop


def owner(ped: str, collection: str, slot: str) -> str:
    return "_".join(x for x in (ped, "p" if is_prop(slot) else "", collection) if x)


def model(slot: str, number: int, raced: bool = False, alternate: int = 0) -> str:
    base = f"{slot}_{number:03d}" + ("" if is_prop(slot) else "_r" if raced else "_u")
    return base + (f"_{alternate}" if alternate else "")


def texture(slot: str, number: int, index: int, raced: bool = False) -> str:
    return f"{slot}_diff_{number:03d}_{LETTERS[index]}" + ("" if is_prop(slot) else "_whi" if raced else "_uni")


def collection_name(pack: str, ped: str, part: int = 1) -> str:
    """The name scripts use: my_pack_m, my_pack_f, my_pack_m_2 for the second part of a large pack."""
    letter = next((k for k, v in PEDS.items() if v == ped), ped)
    return f"{pack}_{letter}" + (f"_{part}" if part > 1 else "")
