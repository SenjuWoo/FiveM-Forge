"""Vanilla and add-on ped identity decoder, search, visual contact sheets and server NPC scanner."""
from __future__ import annotations

import json
import re
import shutil
import tempfile
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from .. import blend, data, jslite, luaparse as lp, pictures, place, rage, vanilla
from ..server import scope
from ..util import ForgeError, clip, fitting, plain_comments, read_text
from . import peds as addon_peds

_SLOTS = ("head", "berd", "hair", "uppr", "lowr", "hand", "feet", "teef", "accs", "task", "decl", "jbib")
_SLOT_PART_RX = re.compile(r"^(" + "|".join(_SLOTS) + r")_(\d{3})_([a-z0-9]+)$", re.I)
_SLOT_TEX_RX = re.compile(r"^(" + "|".join(_SLOTS) + r")_diff_(\d{3})_([a-z])_([a-z0-9]+)$", re.I)
_SKIP_DIRS = {".git", "node_modules", ".forge", "stream", "stream_enhanced"}
_PED_PREFIX_RX = re.compile(
    r"^(?:a_[mf]_[ymo]|a_c|s_[mf]_[ymo]|g_[mf]_[ymo]|g_f|u_[mf]_[ymo]|ig|cs|csb|mp_[mfsg]|hc|player)_",
    re.I,
)

# Exact names for GTA V story, protagonist, freemode and common role peds.
_EXACT_WHO: dict[str, str] = {
    "player_zero": "Michael De Santa (protagonist)",
    "player_one": "Franklin Clinton (protagonist)",
    "player_two": "Trevor Philips (protagonist)",
    "mp_m_freemode_01": "GTA Online Male Freemode (player base)",
    "mp_f_freemode_01": "GTA Online Female Freemode (player base)",
    "mp_m_shopkeep_01": "24/7 Convenience Store Clerk",
    "mp_m_boatstaff_01": "Dock / Boat Staff",
    "mp_m_bogdangoon": "Bogdan / Russian Henchman",
    "mp_m_claude_01": "Claude (GTA III heritage)",
    "mp_m_cocaine_01": "Cocaine Lab Worker",
    "mp_f_cocaine_01": "Female Cocaine Lab Worker",
    "mp_m_counterfeit_01": "Counterfeit Cash Worker",
    "mp_f_counterfeit_01": "Female Counterfeit Cash Worker",
    "mp_m_exarmy_01": "Ex-Military Gunrunner",
    "mp_m_execpa_01": "Male Executive Assistant",
    "mp_f_execpa_01": "Female Executive Assistant",
    "mp_f_execpa_02": "Female Executive Assistant (alt)",
    "mp_m_famdd_01": "Families Gang Member",
    "mp_m_fibsec_01": "FIB Security Agent",
    "mp_m_forgery_01": "Document Forgery Worker",
    "mp_f_forgery_01": "Female Document Forgery Worker",
    "mp_m_g_vagfun_01": "Vagos Gang Enforcer",
    "mp_m_marston_01": "John Marston (RDR heritage)",
    "mp_m_meth_01": "Meth Lab Worker",
    "mp_f_meth_01": "Female Meth Lab Worker",
    "mp_m_niko_01": "Niko Bellic (GTA IV heritage)",
    "mp_m_securoguard_01": "SecuroServ Armed Guard",
    "mp_m_waremech_01": "Warehouse Mechanic",
    "mp_m_weapexp_01": "Weapons Expert",
    "mp_m_weapwork_01": "Bunker Weapons Worker",
    "mp_m_weed_01": "Weed Farm Worker",
    "mp_f_weed_01": "Female Weed Farm Worker",
    "mp_s_m_armoured_01": "Gruppe Sechs Armoured Guard",
    "ig_abigail": "Abigail Mathers",
    "ig_agatha": "Agatha Baker (Casino Manager)",
    "ig_agent": "Agent 14",
    "ig_amandatownley": "Amanda De Santa",
    "ig_andreas": "Andreas Sanchez (FIB)",
    "ig_ashley": "Ashley Butler (Lost MC)",
    "ig_avon": "Avon Hertz",
    "ig_ballasog": "Ballas OG",
    "ig_bankman": "Bank Manager / Teller",
    "ig_barry": "Barry (activist)",
    "ig_benny": "Benny (Original Motor Works)",
    "ig_bestmen": "Best Man",
    "ig_beverly": "Beverly Felton (paparazzi)",
    "ig_brad": "Brad Snider",
    "ig_bride": "Bride",
    "ig_casey": "Casey (Security)",
    "ig_chef": "Chef (Trevor's meth cook)",
    "ig_chef2": "Chef 2",
    "ig_chengsr": "Wei Cheng (Triad Boss)",
    "ig_chrisformage": "Cris Formage (Epsilon)",
    "ig_clay": "Clay Simons (Lost MC)",
    "ig_claypain": "Claypain",
    "ig_cletus": "Cletus Ewing (hunter)",
    "ig_dale": "Dale",
    "ig_davenorton": "Dave Norton (FIB)",
    "ig_denise": "Denise Clinton",
    "ig_devin": "Devin Weston",
    "ig_dom": "Dom Beasley",
    "ig_dreyfuss": "Peter Dreyfuss",
    "ig_drfriedlander": "Dr. Isiah Friedlander",
    "ig_fabien": "Fabien LaRouche (yoga)",
    "ig_fbisuit_01": "FIB Suit Agent",
    "ig_floyd": "Floyd Hebert",
    "ig_groom": "Groom",
    "ig_hao": "Hao (street racer)",
    "ig_hunter": "Hunter",
    "ig_janet": "Janet",
    "ig_jay_norris": "Jay Norris (Lifeinvader)",
    "ig_jewelass": "Vangelico Jewelry Clerk",
    "ig_jimmyboston": "Jimmy Boston",
    "ig_jimmydisanto": "Jimmy De Santa",
    "ig_joeminuteman": "Joe (Minuteman)",
    "ig_johnnyklebitz": "Johnny Klebitz (Lost MC)",
    "ig_josef": "Josef (Minuteman)",
    "ig_josh": "Josh Bernstein",
    "ig_karen_daniels": "Karen Daniels (IAA)",
    "ig_kerrymcintosh": "Kerry McIntosh",
    "ig_lamardavis": "Lamar Davis",
    "ig_lazlow": "Lazlow Jones",
    "ig_lestercrest": "Lester Crest",
    "ig_lestercrest_2": "Lester Crest (Doomsday)",
    "ig_lestercrest_3": "Lester Crest (Casino Heist)",
    "ig_lifeinvad_01": "Lifeinvader Programmer 1",
    "ig_lifeinvad_02": "Lifeinvader Programmer 2",
    "ig_magenta": "Magenta",
    "ig_manuel": "Manuel",
    "ig_marnie": "Marnie Allen (Epsilon)",
    "ig_maryann": "Mary-Ann Quinn",
    "ig_maude": "Maude Eccles (bounty hunter)",
    "ig_michelle": "Michelle",
    "ig_milton": "Milton McIlroy",
    "ig_molly": "Molly Schultz",
    "ig_mrk": "Ferdinand Kerimov (Mr. K)",
    "ig_mrs_thornhill": "Mrs. Thornhill",
    "ig_mrsphillips": "Mrs. Philips",
    "ig_natalia": "Natalia",
    "ig_nervousron": "Nervous Ron Jakowski",
    "ig_nigel": "Nigel",
    "ig_old_man1a": "Old Man 1",
    "ig_old_man2": "Old Man 2",
    "ig_omega": "Omega",
    "ig_oneil": "O'Neil Brother",
    "ig_orleans": "Bigfoot / Orleans",
    "ig_ortega": "Ortega (Aztecas)",
    "ig_paige": "Paige Harris",
    "ig_paper": "Agent ULP (IAA)",
    "ig_patricia": "Patricia Madrazo",
    "ig_popov": "Popov",
    "ig_priest": "Priest",
    "ig_prolsec_02": "Prologue Security Guard",
    "ig_ramp_gang": "Rampage Gang Member",
    "ig_ramp_hic": "Rampage Hillbilly",
    "ig_ramp_hipster": "Rampage Hipster",
    "ig_ramp_mex": "Rampage Vagos",
    "ig_rashcosvki": "Maxim Rashkovsky",
    "ig_roccopelosi": "Rocco Pelosi",
    "ig_russiandrunk": "Russian Drunk",
    "ig_screen_writer": "Screenwriter",
    "ig_siemonyetarian": "Simeon Yetarian (PDM Dealer)",
    "ig_solomon": "Solomon Richards",
    "ig_stevehains": "Steve Haines (FIB)",
    "ig_stretch": "Harold 'Stretch' Joseph",
    "ig_talina": "Taliana Martinez",
    "ig_tanisha": "Tanisha Jackson",
    "ig_taocheng": "Tao Cheng",
    "ig_taostranslator": "Tao's Translator",
    "ig_tenniscoach": "Tennis Coach",
    "ig_terry": "Terry Thorpe (Lost MC)",
    "ig_tomepsilon": "Tom (Epsilon)",
    "ig_tonya": "Tonya Wiggins (Tow Truck)",
    "ig_tracydisanto": "Tracey De Santa",
    "ig_trafficwarden": "Traffic Warden",
    "ig_tylerdix": "Tyler Dixon",
    "ig_vagspeak": "Vagos Spokesperson",
    "ig_wade": "Wade Hebert",
    "ig_zimbor": "Zimbor",
    "csb_agent": "Agent 14 (cutscene)",
    "csb_burgerdrug": "Burger Shot / Fast Food Worker",
    "csb_customer": "Store Customer",
    "csb_mp_agent14": "Agent 14 (Online)",
    "csb_reporter": "News Reporter",
    "csb_stripper_01": "Stripper 1",
    "csb_stripper_02": "Stripper 2",
    "csb_tonyprince": "Gay Tony Prince",
    "csb_undercover": "Undercover Officer",
    "csb_vincent": "Vincent Effenburger (Security)",
    "a_c_chop": "Chop (Rottweiler)",
    "a_c_chop_02": "Chop (Older Rottweiler)",
    "a_c_husky": "Husky Dog",
    "a_c_poodle": "Poodle Dog",
    "a_c_pug": "Pug Dog",
    "a_c_retriever": "Golden Retriever Dog",
    "a_c_rottweiler": "Rottweiler Dog",
    "a_c_shepherd": "Australian Shepherd Dog",
    "a_c_westy": "West Highland Terrier",
    "u_m_m_jesus_01": "Jesse (Jesus lookalike)",
    "u_m_y_imporage": "Impotent Rage Superhero",
    "u_m_y_rsranger_01": "Republican Space Ranger",
    "u_m_y_pogo_01": "Pogo the Space Monkey",
    "u_m_y_zombie_01": "Zombie Street Performer",
    "u_m_y_abner": "Abner",
    "u_m_y_babyd": "Baby D",
    "u_m_y_burgerdrug_01": "Burger Shot Clerk",
    "u_m_y_chip": "Chip",
    "u_m_y_cyclist_01": "Cyclist",
    "u_m_y_fibmugger_01": "FIB Mugger",
    "u_m_y_guido_01": "Guido",
    "u_m_y_gunvend_01": "Gun Vendor (Ammu-Nation)",
    "u_m_y_justin": "Justin",
    "u_m_y_mani": "Mani",
    "u_m_y_militarybum": "Veteran / Military Bum",
    "u_m_y_paparazzi": "Paparazzi",
    "u_m_y_party_01": "Partygoer",
    "u_m_y_prisoner_01": "Bolingbroke Prisoner",
    "u_m_y_proldriver_01": "Prologue Driver",
    "u_m_y_sbike": "Sport Bike Rider",
    "u_m_y_staggrm_01": "Stag Groom",
    "u_m_y_tattoo_01": "Tattoo Artist",
    "u_m_m_bankman": "Bank Guard / Manager",
    "u_m_m_bikehire_01": "Bike Rental Clerk",
    "u_m_m_fibarchitect": "FIB Architect",
    "u_m_m_filmdirector": "Film Director",
    "u_m_m_glenstank_01": "Glen Stank",
    "u_m_m_griff_01": "Griff",
    "u_m_m_jewelsec_01": "Jewelry Store Security",
    "u_m_m_jewelthief": "Jewelry Thief",
    "u_m_m_markfost": "Mark Fostenburg",
    "u_m_m_partytarget": "Party Target",
    "u_m_m_prolsec_01": "Prologue Security",
    "u_m_m_promourn_01": "Mourner",
    "u_m_m_rivalpap": "Rival Paparazzi",
    "u_m_m_spyactor": "Spy Actor",
    "u_m_m_streetart_01": "Street Artist",
    "u_m_m_willyfist": "Willy Fist",
    "s_m_y_ammucity_01": "Ammu-Nation Clerk",
    "s_m_m_ammucountry": "County Ammu-Nation Clerk",
    "s_m_m_gentransport": "Bus / Transport Driver",
    "s_m_m_autoshop_01": "Auto Shop Mechanic",
    "s_m_m_autoshop_02": "Auto Shop Mechanic 2",
    "s_m_y_casino_01": "Casino Staff",
    "s_f_y_casino_01": "Casino Staff",
    "s_m_y_cop_01": "LSPD Police Officer",
    "s_f_y_cop_01": "LSPD Female Police Officer",
    "s_m_y_sheriff_01": "Blaine County Sheriff Deputy",
    "s_f_y_sheriff_01": "Female Sheriff Deputy",
    "s_m_y_hwaycop_01": "Highway Patrol Trooper",
    "s_m_m_snowcop_01": "Snow / North Yankton Police",
    "s_m_y_swat_01": "SWAT / NOOSE Tactical Officer",
    "s_m_y_ranger_01": "Park Ranger",
    "s_f_y_ranger_01": "Female Park Ranger",
    "s_m_m_paramedic_01": "EMS Paramedic",
    "s_m_y_fireman_01": "LSFD Firefighter",
    "s_m_m_doctor_01": "Hospital Doctor",
    "s_m_m_scientist_01": "Humane Labs Scientist",
    "s_m_m_armoured_01": "Armoured Bank Truck Guard",
    "s_m_m_armoured_02": "Armoured Bank Truck Guard 2",
    "s_m_y_blackops_01": "Black Ops Tactical Guard",
    "s_m_y_blackops_02": "Black Ops Tactical Guard 2",
    "s_m_y_blackops_03": "Black Ops Tactical Guard 3",
    "s_m_m_highsec_01": "High-Security Guard",
    "s_m_m_highsec_02": "High-Security Guard 2",
    "s_m_m_security_01": "Security Guard",
    "s_m_y_chef_01": "Chef",
    "s_m_m_linecook": "Line Cook",
    "s_m_y_barman_01": "Male Bartender",
    "s_f_y_bartender_01": "Female Bartender",
    "s_m_y_waiter_01": "Waiter",
    "s_m_y_valet_01": "Valet Attendant",
    "s_m_y_dealer_01": "Street Drug Dealer",
    "s_m_y_garbage": "Sanitation / Garbage Worker",
    "s_m_m_postal_01": "GoPostal / Mail Carrier",
    "s_m_m_trucker_01": "Trucker",
    "s_m_y_construct_01": "Construction Worker",
    "s_m_y_construct_02": "Construction Worker 2",
    "s_m_y_dockwork_01": "Dock Worker",
    "s_m_m_dockwork_01": "Senior Dock Worker",
    "s_m_y_airworker": "Airport Ground Worker",
    "s_m_m_pilot_01": "Airline Pilot",
    "s_m_y_pilot_01": "Pilot",
    "s_m_y_prismuscl_01": "Muscular Prisoner",
    "s_m_y_prisoner_01": "Prisoner",
    "s_m_m_prisguard_01": "Prison Guard",
    "s_m_m_janitor": "Janitor",
    "s_m_m_gardener_01": "Gardener",
    "s_m_m_lathandy_01": "Handyman",
    "s_m_m_lifeinvad_01": "Lifeinvader Employee",
    "s_m_m_migrant_01": "Day Laborer",
    "s_m_m_movalien_01": "Movie Alien Costume",
    "s_m_m_movprem_01": "Movie Premiere Guest",
    "s_m_m_movspace_01": "Movie Astronaut Costume",
    "s_m_m_strperf_01": "Street Performer",
    "s_m_m_strpreach_01": "Street Preacher",
    "s_m_m_strvend_01": "Street Vendor",
    "s_m_m_ups_01": "Courier Driver",
    "s_m_m_ups_02": "Courier Driver 2",
    "s_m_y_clown_01": "Clown",
    "s_m_y_mime": "Mime",
    "s_m_y_pestcont_01": "Pest Control Worker",
    "s_m_y_robber_01": "Masked Robber",
    "s_m_y_shop_mask": "Mask Shop Clerk",
    "s_m_y_uscg_01": "Coast Guard",
    "s_m_y_winclean_01": "Window Cleaner",
    "s_m_y_xmech_01": "Mechanic",
    "s_m_y_xmech_02": "Mechanic 2",
}

_STEM_WHO: dict[str, str] = {
    "cop": "Police Officer",
    "sheriff": "Sheriff Deputy",
    "hwaycop": "Highway Patrol",
    "snowcop": "Snow Police",
    "swat": "SWAT / NOOSE",
    "fibsec": "FIB Security",
    "ranger": "Park Ranger",
    "paramedic": "EMS Paramedic",
    "fireman": "Firefighter",
    "doctor": "Doctor",
    "scientist": "Scientist",
    "gentransport": "Transport / Bus Driver",
    "autoshop": "Auto Shop Mechanic",
    "armoured": "Armoured Guard",
    "blackops": "Black Ops Guard",
    "security": "Security Guard",
    "highsec": "High-Security Guard",
    "bouncer": "Club Bouncer",
    "barman": "Bartender",
    "bartender": "Bartender",
    "chef": "Chef",
    "linecook": "Line Cook",
    "waiter": "Waiter",
    "waitress": "Waitress",
    "prisoner": "Prisoner",
    "prismuscl": "Prisoner",
    "prisguard": "Prison Guard",
    "marine": "Military",
    "armymech": "Military Mechanic",
    "pilot": "Pilot",
    "airworker": "Airport Worker",
    "business": "Businessperson",
    "bevhills": "Rockford Hills Rich",
    "downtown": "Downtown Civilian",
    "eastsa": "East LS Civilian",
    "vinewood": "Vinewood Civilian",
    "salton": "Sandy Shores Local",
    "beach": "Beachgoer",
    "surfer": "Surfer",
    "sunbathe": "Sunbather",
    "skater": "Skater",
    "cyclist": "Cyclist",
    "runner": "Runner / Jogger",
    "hiker": "Hiker",
    "golfer": "Golfer",
    "tennis": "Tennis Player",
    "yoga": "Yoga Practitioner",
    "hipster": "Hipster",
    "tourist": "Tourist",
    "student": "Student",
    "migrant": "Laborer",
    "gardener": "Gardener",
    "dockwork": "Dock Worker",
    "construct": "Construction Worker",
    "garbage": "Garbage Worker",
    "postal": "Postal Worker",
    "trucker": "Trucker",
    "cntrybar": "Country Bar Patron",
    "farmer": "Farmer",
    "chicold": "Triad Member",
    "chigoon": "Triad Enforcer",
    "chiboss": "Triad Boss",
    "ballaeast": "Ballas Gang",
    "ballaorig": "Ballas Gang",
    "ballasout": "Ballas Gang",
    "famca": "Families Gang",
    "famdnf": "Families Gang",
    "famfor": "Families Gang",
    "mexgoon": "Vagos Gang",
    "mexboss": "Vagos Boss",
    "mexgang": "Vagos Gang",
    "lost": "Lost MC Biker",
    "salvagoon": "Marabunta Grande",
    "salvaboss": "Marabunta Boss",
    "korean": "Korean Mob",
    "korlieut": "Korean Mob Lieutenant",
    "korboss": "Korean Mob Boss",
    "armboss": "Armenian Mob Boss",
    "armgoon": "Armenian Mob",
    "armlieut": "Armenian Mob Lieutenant",
    "stripper": "Stripper",
    "hooker": "Streetwalker",
    "prostitute": "Streetwalker",
    "dealer": "Street Dealer",
    "clown": "Clown",
    "mime": "Mime",
    "jesus": "Jesus Lookalike",
    "zombie": "Zombie Performer",
    "imporage": "Superhero Costume",
    "rsranger": "Space Ranger Costume",
    "stlat": "Street Civilian",
    "stbla": "Street Civilian",
    "stwhi": "Street Civilian",
    "genstreet": "Street Civilian",
    "motox": "Motocross / Biker",
    "biker": "Biker",
    "judge": "Judge",
    "lawyer": "Lawyer",
    "priest": "Priest",
    "shopkeep": "Store Clerk",
    "ammucity": "Gun Store Clerk",
    "valet": "Valet",
    "janitor": "Janitor",
    "xmech": "Mechanic",
    "hillbilly": "Hillbilly",
    "rurmeth": "Rural Meth User",
    "methhead": "Meth User",
    "tramp": "Homeless / Tramp",
    "bum": "Homeless",
    "skidrow": "Skid Row Local",
    "soucent": "South Central Civilian",
    "ktown": "Koreatown Civilian",
    "polynesian": "Polynesian Civilian",
    "indian": "Indian Civilian",
    "latino": "Latino Civilian",
    "afriamer": "African-American Civilian",
    "malibu": "Chumash / Malibu Local",
    "fitness": "Fitness / Gym Goer",
    "clubcust": "Nightclub Guest",
    "clubbar": "Nightclub Bartender",
    "casino": "Casino Guest",
    "smartcaspat": "Casino Patron",
    "beachvesp": "Vespucci Beachgoer",
    "jet": "Jet Ski Rider",
    "musclebeach": "Muscle Beach Body",
    "bodybuild": "Bodybuilder",
    "juggalo": "Juggalo",
    "hazmat": "Hazmat Worker",
    "undercover": "Undercover Officer",
    "guard": "Guard",
}

_PREFIX_INFO: list[tuple[str, str, str]] = [
    ("a_m_y_", "Ambient Young Male", "male"),
    ("a_m_m_", "Ambient Middle-Aged Male", "male"),
    ("a_m_o_", "Ambient Old Male", "male"),
    ("a_f_y_", "Ambient Young Female", "female"),
    ("a_f_m_", "Ambient Middle-Aged Female", "female"),
    ("a_f_o_", "Ambient Old Female", "female"),
    ("a_c_", "Animal", "animal"),
    ("s_m_y_", "Service Male", "male"),
    ("s_m_m_", "Service Male", "male"),
    ("s_m_o_", "Service Older Male", "male"),
    ("s_f_y_", "Service Female", "female"),
    ("s_f_m_", "Service Female", "female"),
    ("g_m_y_", "Gang Male", "male"),
    ("g_m_m_", "Gang Male", "male"),
    ("g_m_o_", "Gang Older Male", "male"),
    ("g_f_y_", "Gang Female", "female"),
    ("g_f_m_", "Gang Female", "female"),
    ("g_f_", "Gang Female", "female"),
    ("g_m_", "Gang Male", "male"),
    ("u_m_y_", "Unique Male", "male"),
    ("u_m_m_", "Unique Male", "male"),
    ("u_m_o_", "Unique Older Male", "male"),
    ("u_f_y_", "Unique Female", "female"),
    ("u_f_m_", "Unique Female", "female"),
    ("u_f_o_", "Unique Older Female", "female"),
    ("ig_", "Story Character", "unknown"),
    ("csb_", "Cutscene Character", "unknown"),
    ("cs_", "Cutscene Character", "unknown"),
    ("mp_m_", "Multiplayer Male", "male"),
    ("mp_f_", "Multiplayer Female", "female"),
    ("mp_s_", "Multiplayer Service", "unknown"),
    ("mp_g_", "Multiplayer Gang", "unknown"),
    ("hc_", "Heist Crew", "unknown"),
    ("player_", "Protagonist", "male"),
    ("p_", "Protagonist", "male"),
]


FEMALE = {"ig_paige", "csb_paige", "ig_talina"}  # the game files call their type civmale
NOT_PEOPLE = "helper model of the game, no person"


def _vanilla_rows() -> dict[str, dict]:
    """The `peds` table by name; empty until `fivemforge setup gamedata` has run."""
    try:
        t = data.table("peds")
    except ForgeError:
        return {}
    return {str(r[0]).lower(): dict(zip(t.columns, r)) for r in t.rows if r and r[0]}


def _prefix_meta(name: str) -> tuple[str, str, str]:
    for prefix, category, gender in _PREFIX_INFO:
        if name.startswith(prefix):
            return category, gender, name[len(prefix):]
    return "Custom / Other", "unknown", name


def _same_person(name: str) -> str:
    """The ig_ ped behind a cutscene double or a second version of it, else ""."""
    stem = re.sub(r"^(?:cs|csb|ig)_", "", name)
    if stem == name:
        return ""
    for s in (stem, re.sub(r"_0?\d+$", "", stem)):
        for prefix in ("ig_", "cs_", "csb_"):
            if prefix + s != name and prefix + s in _EXACT_WHO:
                return prefix + s
    return ""


def _joined(label: str, said: str) -> str:
    """The game's own word first; what the forge knows beside it, unless that says the same."""
    def words(t):
        return set(re.findall(r"[a-z0-9]+", t.lower()))
    if not label or not said:
        return label or said
    if words(label) <= words(said):
        return said
    return label if words(said) <= words(label) else f"{label} ({said})"


def describe_ped(name: str, row: dict | None = None, *, source: str = "vanilla") -> dict:
    """An identity card: who it is, gender, group, voice, walk."""
    low = name.strip().lower()
    row = row or {}
    category, gender, stem = _prefix_meta(low)
    kind, group, label = (str(row.get(k) or "") for k in ("ped_type", "group", "label"))
    if gender == "unknown":
        hay = f"{kind} {group}".lower()
        gender = next((g for g in ("female", "male", "animal") if g in hay), gender)
    if low in FEMALE:
        gender = "female"

    twin = _same_person(low)
    said = _EXACT_WHO.get(low) or (f"{_EXACT_WHO[twin]}, {'cutscene' if low.startswith('cs') else 'another version'}" if twin else "")
    if low.startswith("slod_") or low == "mp_headtargets":
        said, category = NOT_PEOPLE, "Helper"
    if not said:
        base = re.sub(r"_0?\d+[a-z]?$", "", stem)
        said = next((_STEM_WHO[c] for c in (stem, base, *stem.split("_")) if c in _STEM_WHO), "")
    plain = " ".join(t.title() for t in stem.split("_") if t and not t.isdigit()) or stem
    who = _joined(label, said) or f"{plain} ({category})"
    if who == said and low not in _EXACT_WHO and not twin and category.lower() not in who.lower() and said != NOT_PEOPLE:
        who = f"{who} ({category})"
    build = str(row.get("build") or "")
    return {
        "name": low,
        "who": who,
        "label": label,
        "category": category,
        "gender": gender,
        "group": group or category.lower(),
        "ped_type": kind.lower(),
        **{k: str(row.get(k) or "") for k in ("voice", "walk", "relationship", "dlc")},
        "head_blend": bool(row.get("head_blend")),
        "build": int(build) if build.isdigit() else None,
        "source": source,
    }


def _addons(resources: list) -> dict[str, dict]:
    """Peds that resources bring: from peds.meta and from stream/."""
    out: dict[str, dict] = {}
    for res in resources:
        entries: dict[str, dict] = {}
        for rel in res.files:
            p = res.path / rel
            if not rel.lower().endswith(".meta") or "ped" not in rel.lower():
                continue
            try:
                if not addon_peds.is_meta(p):
                    continue
                root = ET.fromstring(plain_comments(p.read_bytes().lstrip(b"\xef\xbb\xbf \r\n\t")))
            except (OSError, ValueError, ET.ParseError):
                continue  # `ped check` reports it
            for item in root.iterfind("InitDatas/Item"):
                name = (item.findtext("Name") or "").strip().lower()
                if name:
                    entries[name] = {k: (item.findtext(tag) or "").strip() for k, tag in (
                        ("ped_type", "Pedtype"), ("walk", "MovementClipSet"), ("voice", "PedVoiceGroup"), ("relationship", "RelationshipGroup"))}
        files = [res.path / f for f in res.files if f.lower().startswith(("stream/", "stream_enhanced/"))]
        models = {p.name.lower(): p for p in (addon_peds.find(files) if files else ())}
        for name in sorted({*entries, *models}):
            ped = models.get(name)
            info = describe_ped(name, entries.get(name), source=res.name)
            info["kind"] = "streamed" if ped and ped.streamed else "packed"
            if ped:
                info["files"] = {k: str(v) for k, v in ped.files.items()}
                info["pieces"] = {k: str(v) for k, v in ped.pieces.items()}
            out[name] = info
    return out


def scan_addon_peds(server_path) -> dict[str, dict]:
    return _addons(scope.of(server_path).resources)


def is_known_ped(name: str, server=None) -> bool:
    low = name.strip().lower()
    return bool(low) and (low in _vanilla_rows() or low in _EXACT_WHO or bool(server) and low in scan_addon_peds(server))


def find_peds(query: str = "", *, server=None, group: str = "", gender: str = "", build: int | None = None, limit: int | None = None,
              full: bool = False) -> dict:
    """Search the peds of the game, and of a server when one is given."""
    s = scope.of(server) if server else None
    build = s.build_for(build) if s else build
    rows = [*(_addons(s.resources).values() if s else ()), *(describe_ped(n, r) for n, r in sorted(_vanilla_rows().items()))]
    if not rows:
        raise ForgeError("the ped table is not here yet", "it comes with the game data", next="fivemforge setup gamedata")
    words, group, gender = query.lower().split(), group.strip().lower(), gender.strip().lower()
    hits = []
    for p in rows:
        text = " ".join(str(p[k] or "") for k in ("name", "who", "label", "category", "group", "ped_type", "voice", "relationship", "source")).lower()
        if (build and p["build"] and p["build"] > build or gender and p["gender"] != gender or not all(w in text for w in words)
                or group and group not in f"{p['group']} {p['category']} {p['ped_type']} {p['relationship']}".lower()):
            continue
        hits.append({
            "name": p["name"], "who": p["who"], "gender": p["gender"], "category": p["category"],
            **{k: p[k] for k in ("ped_type", "voice", "walk", "build") if p[k]},
            **({"source": p["source"]} if p["source"] != "vanilla" else {}),
        })
    shown = hits if full else hits[:fitting(hits, limit, 25, 6500)]
    return {
        "ok": True,
        "total": len(hits),
        "shown": len(shown),
        **({"build": build} if build else {}),
        "peds": shown,
        **({"not_shown": f"{len(hits) - len(shown)} more: add words, --full or --limit"} if len(hits) > len(shown) else {}),
    }


# ---- pictures ----------------------------------------------------------------------------------------------------------------


def _outfit(parts: list[tuple[str, str, object]], variant: int) -> tuple[list, list]:
    """One drawable and its first texture per slot out of [(item, "ydd" or "ytd", where it is)]."""
    models: dict[str, dict[int, tuple]] = {}
    textures: dict[tuple[str, int], list] = {}
    for item, kind, at in sorted(parts, key=lambda p: p[0]):
        m = (_SLOT_PART_RX if kind == "ydd" else _SLOT_TEX_RX).match(item)
        if m and kind == "ydd":
            models.setdefault(m[1].lower(), {}).setdefault(int(m[2]), (item, at))
        elif m:
            textures.setdefault((m[1].lower(), int(m[2])), []).append((item, at))
    ydds, ytds = [], []
    for slot in _SLOTS:
        if slot in models:
            i = variant if variant in models[slot] else min(models[slot])
            ydds.append(models[slot][i])
            ytds += textures.get((slot, i), [])[:1]
    return ydds, ytds


def view_peds(model_names: list[str], out_file, *, server=None, variant: int = 0, closeup: bool = False, size: int | None = None,
              force: bool = False) -> dict:
    """A labelled contact sheet of up to 16 peds, one outfit each."""
    asked = list(dict.fromkeys(m.strip() for m in model_names if m.strip()))
    if not asked:
        raise ForgeError("no ped names given", "fivemforge ped view s_m_y_cop_01 ig_bankman --out peds.png")
    if variant < 0:
        raise ForgeError(f"--variant {variant}", "variants count from 0")
    target = pictures.place(out_file, "peds_sheet.png", force)
    chosen, rows, addons = asked[:16], _vanilla_rows(), scan_addon_peds(server) if server else {}
    found, missing = [], []
    for raw in chosen:
        name = raw.lower()
        if name.startswith("0x"):
            try:
                name = next((n["name"].lower() for n in (vanilla.names(int(name, 16)) if vanilla.ready() else ())), name)
            except ValueError:
                raise ForgeError(f"{raw} is no hash", "0x and up to eight digits 0-9, a-f") from None
        if name in addons:
            info = addons[name]
            files, pieces = info.get("files") or {}, info.get("pieces") or {}
            if ".ydd" in files:
                ydds = [(name, Path(files[".ydd"]))]
                ytds = [(name, Path(files[".ytd"]))] if ".ytd" in files else []
            else:
                ydds, ytds = _outfit([(Path(p).stem.lower(), Path(p).suffix.lower()[1:], Path(p)) for k, p in pieces.items() if not k.startswith("p/")], variant)
        elif not vanilla.ready():
            ydds = []
        else:
            info = describe_ped(name, rows.get(name))
            pack, book = vanilla.file(name, "ydd"), vanilla.file(name, "ytd")
            if pack:
                info["kind"], ydds, ytds = "packed", [(name, pack["at"])], [(name, book["at"])] if book else []
            else:
                info["kind"] = "streamed"
                found_parts = vanilla._ask("SELECT name, kind, at FROM files WHERE name LIKE ? AND kind IN ('ydd', 'ytd')", f"{name}^%")
                ydds, ytds = _outfit([(n.lower().rpartition("^")[2], kind, at) for n, kind, at in found_parts], variant)
        if ydds:
            found.append({"name": name, "info": info, "ydds": ydds, "ytds": ytds})
        else:
            missing.append(raw)
    if not found:
        if not vanilla.ready():
            raise ForgeError("the game is not indexed yet", "about a minute, reads your GTA V Legacy without changing it", next="fivemforge vanilla index")
        raise ForgeError(f"no ped is called {', '.join(missing)}", "check the name", next="fivemforge ped find <words>")

    game = list(dict.fromkeys(at for e in found for _, at in (*e["ydds"], *e["ytds"]) if not isinstance(at, Path)))
    got = place.fetch(game) if game else {}
    with tempfile.TemporaryDirectory(prefix="forge-pedsheet-") as td:
        tmp, jobs, scene = Path(td), [], []
        for i, e in enumerate(found):
            folder = tmp / f"ped{i:02d}"
            textures = folder / "textures"
            textures.mkdir(parents=True)
            files = []
            for ext, items, where in (("ydd", e["ydds"], folder), ("ytd", e["ytds"], textures)):
                for stem, at in items:
                    path = at if isinstance(at, Path) else got.get(at)
                    if path:
                        jobs.append((path, where / f"{stem}.{ext}.xml"))
                        if ext == "ydd":
                            files.append(f"{stem}.ydd.xml")
            if not files:
                missing.append(e["name"])
                continue
            scene.append({"name": e["name"], "who": e["info"]["who"], "dir": str(folder), "textures": str(textures), "files": files,
                          "variant": variant, "kind": e["info"]["kind"], "closeup": closeup and e["info"]["gender"] != "animal"})
        if not scene:
            raise ForgeError("the files of these peds could not be taken out of the game", "fivemforge vanilla index reads it again")
        with ThreadPoolExecutor(4) as pool:
            list(pool.map(lambda j: rage.to_xml(*j), jobs))
        for item in scene:
            home = Path(item["textures"])
            for d in sorted(Path(item["dir"]).rglob("*.dds"), key=lambda x: "game" in x.parts):
                if not (home / d.name).exists():
                    shutil.copyfile(d, home / d.name)
        res = blend.run("ped_sheet.py", {"folder": str(tmp), "models": scene, "out": str(target), "size": max(192, min(int(size or 384), 768))})
    pictures.sign(target)
    has = res.get("variants") or {}
    same = [it["name"] for it in scene if variant and it["kind"] == "packed" and variant >= has.get(it["name"], 0)] if variant else []
    return {
        "ok": True,
        "sheet": str(target),
        "count": res.get("count", len(scene)),
        "peds": [{"name": it["name"], "who": it["who"], "kind": it["kind"], "size_m": res.get("sizes", {}).get(it["name"]),
                  **({"variants": has[it["name"]]} if it["name"] in has else {})} for it in scene],
        **({"missing": missing} if missing else {}),
        **({"without_this_variant": same} if same else {}),
        **({"not_shown": asked[16:]} if len(asked) > 16 else {}),
        "note": "one outfit from the front; the light differs in the game"
                + ("; animals are shown whole" if closeup and any(not it["closeup"] for it in scene) else ""),
    }


# ---- which peds the scripts of a server use ------------------------------------------------------------------------------------

_SPAWN = {"CreatePed": (1, 0), "CreatePedInsideVehicle": (2, 1), "SetPlayerModel": (1,)}
_KEY = re.compile(r"(?i)ped|npc|teller|model|driver|skin")
_SURE = re.compile(r"(?i)ped|npc|teller")
_PLAIN = r"""(?:(?:GetHashKey|joaat)\s*\(\s*)?["'`](\w+)["'`]"""
_JS_SPAWN = re.compile(r"\b(?:CreatePed(?:InsideVehicle)?|SetPlayerModel)\s*\((?:[^,\n]+,\s*){1,2}?" + _PLAIN)
_JS_KEY = re.compile(r"""["']?(\w*(?:ped|npc|teller|model|driver|skin)\w*)["']?\s*[:=]\s*(?:""" + _PLAIN + r"|\[([^\[\]]*)\])", re.I)


_JS_VALUE = re.compile(r"[=:]\s*" + _PLAIN)


def _model(node) -> str | None:
    """'name', `name`, GetHashKey('name') or joaat('name')."""
    if node is not None and node.k == "Call" and lp.callee(node) in ("GetHashKey", "joaat") and node.args:
        node = node.args[0]
    return node.value.lower() if node is not None and node.k in ("Str", "Hash") else None


def _spot(node) -> list | None:
    if node is None:
        return None
    values = node.args if node.k == "Call" and re.fullmatch(r"vec(tor)?[34]", lp.callee(node) or "") else None
    if node.k == "Table":
        named = {k.value: v for k, v in node.items if k is not None and k.k == "Str"}
        values = [named[a] for a in "xyz"] if named.keys() >= set("xyz") else None
    try:
        out = [round(float(lp.constant(v)), 2) for v in (values or ())[:3]]
    except (ValueError, TypeError):
        return None
    return out if len(out) == 3 else None


_PED_NAME = re.compile(r"[agsu]_[mfc]_\w|csb?_\w|ig_\w|mp_[mfsg]_\w|hc_\w")  # names only peds have


def _in_lua(tree) -> list[dict]:
    """{model, line, via, sure, coords, scenario} of every ped a script spawns or a config names."""
    out = []
    what = lambda x: id(x.decl) if x.decl is not None else x.name  # noqa: E731  two variables of one name are two
    spawned = {what(n.args[i]) for n in lp.walk(tree) if n.k == "Call" and (at := _SPAWN.get(lp.callee(n))) for i in at
               if i < len(n.args) and n.args[i].k == "Name"}  # local hash = `a_m_y_skater_01` ... CreatePed(4, hash, ...)

    def beside(table) -> dict:
        named = {k.value.lower(): v for k, v in table.items if k is not None and k.k == "Str"}
        spot = next((s for k, v in named.items() if (s := _spot(v))), None)
        scenario = named.get("scenario")
        return {**({"coords": spot} if spot else {}), **({"scenario": scenario.value} if scenario is not None and scenario.k == "Str" else {})}

    def go(n, key: str, near: dict):
        if n.k == "Table":
            near = {**near, **beside(n)}
            for k, v in n.items:
                name = k.value if k is not None and k.k == "Str" else key
                model = _model(v)
                if model and (_KEY.search(name) or _PED_NAME.match(model)):
                    out.append({"model": model, "line": v.line, "via": "config", "sure": bool(_SURE.search(name)), **near})
                else:
                    go(v, name, near)
                if k is not None and k.k in ("Str", "Hash") and _SURE.search(key):  # Peds = { ['a_c_cat_01'] = {...} }
                    out.append({"model": k.value.lower(), "line": k.line, "via": "config", "sure": False, **near})
            return
        if n.k == "Call" and lp.callee(n) in _SPAWN:
            model = next((m for i in _SPAWN[lp.callee(n)] if i < len(n.args) and (m := _model(n.args[i]))), None)
            if model:
                spot = next((s for a in n.args if (s := _spot(a))), None)
                if not spot and lp.callee(n) == "CreatePed":
                    try:
                        spot = [round(float(lp.constant(a)), 2) for a in n.args[-6:-3] if len(n.args) >= 7]
                    except (ValueError, TypeError):
                        spot = None
                out.append({"model": model, "line": n.line, "via": lp.callee(n), "sure": True, **({"coords": spot} if spot else {})})
        if n.k in ("Local", "Assign"):
            names = [(d.name, id(d)) for d in n.decls] if n.k == "Local" else [
                ((lp.dotted(t) or "").rsplit(".", 1)[-1], what(t) if t.k == "Name" else None) for t in n.targets]
            for (name, own), v in zip(names, n.values):
                model = _model(v)
                if model and (_KEY.search(name) or own in spawned or _PED_NAME.match(model)):
                    out.append({"model": model, "line": v.line, "via": "CreatePed" if own in spawned else "config", "sure": bool(_SURE.search(name)) or own in spawned})
                else:
                    go(v, name, {})
            return
        for child in lp.children(n):
            go(child, "", {})

    go(tree, "", {})
    return out


def _in_js(src: str) -> list[dict]:
    src = jslite.strip_comments(src)
    out = [{"model": m[1].lower(), "line": jslite.line_of(src, m.start()), "via": "CreatePed", "sure": True} for m in _JS_SPAWN.finditer(src)]
    for m in _JS_KEY.finditer(src):
        for name in [m[2]] if m[2] else re.findall(_PLAIN, m[3] or ""):
            out.append({"model": name.lower(), "line": jslite.line_of(src, m.start()), "via": "config", "sure": bool(_SURE.search(m[1]))})
    told = {(h["model"], h["line"]) for h in out}
    for m in _JS_VALUE.finditer(src):
        if _PED_NAME.match(m[1].lower()) and (m[1].lower(), line := jslite.line_of(src, m.start(1))) not in told:
            out.append({"model": m[1].lower(), "line": line, "via": "config", "sure": False})
    return out


def used(s: scope.Scope, build: int | None = None, tree=None) -> tuple[list[dict], dict]:
    """(one row per ped model the scripts of a server use, facts about the scan)."""
    build, rows, addons = s.build_for(build), _vanilla_rows(), _addons(s.resources)
    refs: dict[str, dict] = {}
    unread, total = [], 0
    names = re.compile(r"(?i)CreatePed|SetPlayerModel|\b(?:[agsu]_[mfc]_|ig_|csb?_|mp_[mfsg]_|player_|hc_)" + "".join(f"|{re.escape(n)}" for n in addons))
    for r in s.resources:
        for f in r.files:
            p = r.path / f
            if p.suffix.lower() not in (".lua", ".js", ".ts", ".json") or _SKIP_DIRS & set(f.lower().split("/")) or f.lower().endswith("_spec.lua"):
                continue
            if p.stat().st_size > 5_000_000:
                unread.append(f"{r.name}/{f}")
                continue
            src = read_text(p)
            if src.startswith("FXAP") or not names.search(src):
                continue
            if p.suffix.lower() == ".lua":
                try:
                    parsed = tree(p) if tree else lp.parse(src)
                except (lp.LuaSyntaxError, RecursionError):
                    parsed = None
                if parsed is None:
                    unread.append(f"{r.name}/{f}")
                    continue
                hits = _in_lua(parsed)
            else:
                hits = _in_js(src)
            seen = set()
            for h in hits:
                name = h["model"]
                known = name in rows or name in addons or name in _EXACT_WHO
                strange = h["via"] != "config" or h["sure"] and _PED_PREFIX_RX.match(name) or re.match(r"[agsu]_[mfc]_|csb_|ig_", name)
                if not known and not strange or (name, h["line"]) in seen:
                    continue
                seen.add((name, h["line"]))
                total += 1
                row = refs.get(name)
                if row is None:
                    info = addons.get(name) or describe_ped(name, rows.get(name), source="vanilla" if known else "unknown")
                    late = build and info["build"] and info["build"] > build
                    row = refs[name] = {
                        **{k: info[k] for k in ("who", "gender", "category", "source")}, "valid": bool(known and not late) if known or rows else None,
                        **({"issue": f"needs game build {info['build']}, the server runs {build}" if late else "no such model in the game or this server"}
                           if late or not known and rows else {}),
                        "count": 0, "at": [], "resources": [],
                    }
                row["count"] += 1
                if len(row["at"]) < 3:
                    row["at"].append(f"{r.name}/{f}:{h['line']}")
                if r.name not in row["resources"]:
                    row["resources"].append(r.name)
                for k in ("coords", "scenario"):
                    if h.get(k):
                        row.setdefault(k, h[k])
    out = [{"model": n, **refs[n]} for n in sorted(refs)]
    facts = {"build": build, "references": total, "unread": unread, "checked": bool(rows)}
    return out, facts


def scan_server_peds(server_path, query: str = "", *, build: int | None = None, out=None, item_range: str | None = None, limit: int | None = None,
                     full: bool = False, size: int | None = None, force: bool = False) -> dict:
    """Which peds the scripts of a server spawn or list, who they are and whether they exist."""
    if item_range and not out:
        raise ForgeError("--range picks the peds of a sheet", "add --out <picture.png>")
    s = scope.of(server_path)
    if not s.resources:
        raise ForgeError(f"no resources in {server_path}", "give the server folder, its resources folder or one resource")
    rows, facts = used(s, build)
    words = query.lower().split()
    rows = [r for r in rows if all(w in json.dumps(r, ensure_ascii=False).lower() for w in words)]
    unknown = [r for r in rows if r["valid"] is False]
    result = {
        "ok": not unknown,
        **({"build": facts["build"]} if facts["build"] else {}),
        "counts": {
            "unique_peds": len(rows),
            "references": sum(r["count"] for r in rows),
            "unknown_peds": len(unknown),
            "addon_peds": sum(1 for r in rows if r["source"] not in ("vanilla", "unknown")),
        },
        **({} if facts["checked"] else {"note": "names are not checked before `fivemforge setup gamedata`"}),
        **({"unread": clip(facts["unread"], 10)} if facts["unread"] else {}),
    }
    if out:
        good = [r["model"] for r in rows if r["valid"] is not False]
        low, high = pictures.part(item_range, len(good), 16)
        sheet = view_peds(good[low:high], out, server=s.server, size=size, force=force)
        return {**sheet, **result, "range": f"{low}-{high - 1} of {len(good)}",
                **({"unknown": clip([{k: r[k] for k in ("model", "issue", "at")} for r in unknown], 10)} if unknown else {})}
    rows.sort(key=lambda r: r["valid"] is not False)  # what is wrong comes first
    rows = [{**r, "resources": r["resources"][:5]} for r in rows]
    shown = rows if full else rows[:fitting(rows, limit, 30, 6000)]
    return {**result, "peds": shown, **({"not_shown": f"{len(rows) - len(shown)} more: add words, --full or --limit"} if len(rows) > len(shown) else {})}
