"""Vanilla and add-on ped identity decoder, search, visual contact sheets and server NPC scanner."""
from __future__ import annotations

import json
import re
import shutil
import tempfile
import xml.etree.ElementTree as ET
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from .. import blend, data, place, rage, vanilla
from ..resources import find_resources, is_resource
from ..server import startup
from ..util import ForgeError, clip, plain_comments, read_text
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
    "mp_m_famdd_01": "Families Gang Driver",
    "mp_m_fibsec_01": "FIB Security Agent",
    "mp_m_forgery_01": "Document Forgery Worker",
    "mp_f_forgery_01": "Female Document Forgery Worker",
    "mp_m_freemode_01_male": "GTA Online Male Freemode",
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
    "ig_car3guy1": "Car Dealership Worker 1",
    "ig_car3guy2": "Car Dealership Worker 2",
    "ig_casey": "Casey (Security)",
    "ig_chef": "Chef (Trevor's meth cook)",
    "ig_chef2": "Chef 2",
    "ig_chengsr": "Wei Cheng (Triad Boss)",
    "ig_chrisformage": "Cris Formage (Epsilon)",
    "ig_clay": "Clay Simons (Lost MC)",
    "ig_claypain": "Clay (Pain)",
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
    "ig_popov": "Maxim Rashkovsky / Popov",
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
    "csb_paige": "Paige Harris (cutscene)",
    "csb_reporter": "News Reporter",
    "csb_stripper_01": "Stripper 1",
    "csb_stripper_02": "Stripper 2",
    "csb_tonyprince": "Gay Tony Prince",
    "csb_trafficwarden": "Traffic Warden",
    "csb_undercover": "Undercover Officer",
    "csb_vincent": "Vincent Effenburger (Security)",
    "csb_vagspeak": "Vagos Spokesperson",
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
    "u_m_y_hippie_01": "Hippie",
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
    "s_m_m_chemsec_01": "Chemical Plant Security",
    "s_m_m_highsec_01": "High-Security Guard",
    "s_m_m_highsec_02": "High-Security Guard 2",
    "s_m_m_security_01": "Security Guard",
    "s_m_y_bouncer_01": "Club Bouncer",
    "s_m_y_chef_01": "Chef",
    "s_m_m_linecook": "Line Cook",
    "s_m_y_barman_01": "Male Bartender",
    "s_f_y_bartender_01": "Female Bartender",
    "s_m_y_waiter_01": "Waiter",
    "s_f_y_waitress_01": "Waitress",
    "s_m_y_valet_01": "Valet Attendant",
    "s_m_y_dealer_01": "Street Drug Dealer",
    "s_m_y_garbage": "Sanitation / Garbage Worker",
    "s_m_m_postal_01": "GoPostal / Mail Carrier",
    "s_m_m_postal_02": "Post Op Courier",
    "s_m_m_trucker_01": "Trucker",
    "s_m_y_construct_01": "Construction Worker",
    "s_m_y_construct_02": "Construction Worker 2",
    "s_m_y_dockwork_01": "Dock Worker",
    "s_m_m_dockwork_01": "Senior Dock Worker",
    "s_m_y_airworker": "Airport Ground Worker",
    "s_m_m_pilot_01": "Airline Pilot",
    "s_m_m_pilot_02": "Helicopter Pilot",
    "s_m_y_pilot_01": "Pilot",
    "s_m_y_marine_01": "US Marine / Military",
    "s_m_y_marine_02": "US Marine / Military 2",
    "s_m_y_marine_03": "US Marine / Military 3",
    "s_m_m_marine_01": "Marine Officer",
    "s_m_m_marine_02": "Marine Officer 2",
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
    "chemsec": "Chemical Security",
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
    ("g_f_", "Gang Female", "female"),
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
]


def _root_and_profile(server_path) -> tuple[Path, Path, dict]:
    p = Path(server_path)
    if not p.exists():
        raise ForgeError(f"no server or resources folder {p}", "check the path")
    server = p if (p / "resources").is_dir() and not is_resource(p) else (startup.server_of(p) or p)
    res_root = server / "resources" if (server / "resources").is_dir() and not is_resource(server) else p
    profile: dict = {}
    for d in dict.fromkeys((p, server)):
        cfg = d / ".fivemforge.json"
        if cfg.is_file():
            try:
                loaded = json.loads(read_text(cfg))
                if isinstance(loaded, dict):
                    profile = loaded
                    break
            except (OSError, ValueError):
                pass
    return server, res_root, profile


def _filtered_resources(server: Path, res_root: Path, profile: dict) -> list:
    ignored = {str(x).replace("\\", "/").strip("/") for x in (profile.get("ignore_dirs") or ()) if str(x).strip()}
    out = []
    for res in find_resources(res_root):
        try:
            rel = res.path.relative_to(server).as_posix()
        except ValueError:
            rel = res.path.name
        if any(rel == d or rel.startswith(d + "/") for d in ignored):
            continue
        out.append(res)
    return out


def _vanilla_rows() -> dict[str, dict]:
    """Load vanilla ped metadata from the bundled/synced `peds` table."""
    try:
        tbl = data.table("peds")
    except Exception:
        return {}
    cols = list(tbl.columns)
    out: dict[str, dict] = {}
    for r in tbl.rows:
        rec = dict(zip(cols, r))
        name = str(rec.get("name") or "").strip().lower()
        if name:
            out[name] = rec
    return out


def _prefix_meta(name: str) -> tuple[str, str, str]:
    low = name.lower()
    for pfx, cat, gender in _PREFIX_INFO:
        if low.startswith(pfx):
            return cat, gender, low[len(pfx):]
    return "Custom / Other", "unknown", low


def _clean_stem(stem: str) -> str:
    tokens = [t for t in stem.split("_") if t and not t.isdigit()]
    if not tokens:
        return stem.replace("_", " ").title()
    return " ".join(t.title() for t in tokens)


def describe_ped(name: str, row: dict | None = None, *, source: str = "vanilla") -> dict:
    """Build a complete identity card for any vanilla or custom ped name."""
    low = name.strip().lower()
    row = row or {}
    cat, gender, stem = _prefix_meta(low)
    ped_type = str(row.get("ped_type") or "").lower()
    group = str(row.get("group") or "")
    label = str(row.get("label") or "").strip()

    if gender == "unknown":
        if "female" in ped_type or "female" in group.lower():
            gender = "female"
        elif "male" in ped_type or "male" in group.lower():
            gender = "male"
        elif "animal" in ped_type or "animal" in group.lower():
            gender = "animal"

    exact = _EXACT_WHO.get(low)
    stem_hit = ""
    if not exact:
        base_stem = re.sub(r"_0?\d+[a-z]?$", "", stem)
        for cand in (stem, base_stem, *stem.split("_")):
            if cand in _STEM_WHO:
                stem_hit = _STEM_WHO[cand]
                break

    if exact:
        who = exact
    elif label and stem_hit:
        who = f"{label} ({stem_hit})" if stem_hit.lower() not in label.lower() else label
    elif label:
        who = f"{label} — {cat}" if cat not in label else label
    elif stem_hit:
        who = f"{stem_hit} ({cat})" if stem_hit.lower() not in cat.lower() else stem_hit
    else:
        who = f"{_clean_stem(stem)} ({cat})"

    build_val = row.get("build")
    build_num: int | None = None
    if build_val not in (None, ""):
        try:
            build_num = int(build_val)
        except (TypeError, ValueError):
            build_num = None

    return {
        "name": low,
        "who": who,
        "label": label,
        "category": cat,
        "gender": gender,
        "group": group or cat.lower(),
        "ped_type": ped_type,
        "voice": str(row.get("voice") or ""),
        "walk": str(row.get("walk") or ""),
        "relationship": str(row.get("relationship") or ""),
        "head_blend": bool(row.get("head_blend")),
        "dlc": str(row.get("dlc") or ""),
        "build": build_num,
        "source": source,
    }


def scan_addon_peds(server_path) -> dict[str, dict]:
    """Index custom add-on peds defined in peds.meta or stream/ across server resources."""
    server, res_root, profile = _root_and_profile(server_path)
    out: dict[str, dict] = {}
    for res in _filtered_resources(server, res_root, profile):
        meta_entries: dict[str, dict] = {}
        for rel in res.files:
            if rel.lower().endswith(".meta") and "ped" in rel.lower():
                p = res.path / rel
                try:
                    if not addon_peds.is_meta(p):
                        continue
                    root = ET.fromstring(plain_comments(p.read_bytes().lstrip(b"\xef\xbb\xbf \r\n\t")))
                except (OSError, ValueError, ET.ParseError):
                    continue
                for item in root.iterfind("InitDatas/Item"):
                    nm = (item.findtext("Name") or "").strip().lower()
                    if not nm:
                        continue
                    meta_entries[nm] = {
                        "ped_type": (item.findtext("Pedtype") or "").strip(),
                        "walk": (item.findtext("MovementClipSet") or "").strip(),
                        "voice": (item.findtext("PedVoiceGroup") or "").strip(),
                        "relationship": (item.findtext("RelationshipGroup") or "").strip(),
                    }
        stream_files = [res.path / rel for rel in res.files if rel.lower().startswith(("stream/", "stream_enhanced/"))]
        found = addon_peds.find(stream_files) if stream_files else []
        by_name = {p.name.lower(): p for p in found}
        for nm in sorted(set(meta_entries) | set(by_name)):
            ped_obj = by_name.get(nm)
            row = meta_entries.get(nm, {})
            info = describe_ped(nm, row, source=res.name)
            info["kind"] = "streamed" if (ped_obj and ped_obj.streamed) else "packed"
            if ped_obj:
                info["files"] = {k: str(v) for k, v in ped_obj.files.items()}
                info["pieces"] = {k: str(v) for k, v in ped_obj.pieces.items()}
            out[nm] = info
    return out


def is_known_ped(name: str, server=None) -> bool:
    """Return True if `name` is a known vanilla or server add-on ped."""
    low = name.strip().lower()
    if not low:
        return False
    if low in _vanilla_rows() or low in _EXACT_WHO:
        return True
    if server:
        try:
            if low in scan_addon_peds(server):
                return True
        except ForgeError:
            pass
    return False


def _profile_build(server_path) -> int | None:
    if not server_path:
        return None
    try:
        _, _, profile = _root_and_profile(server_path)
    except ForgeError:
        return None
    b = profile.get("build")
    try:
        return int(b) if b is not None else None
    except (TypeError, ValueError):
        return None


def find_peds(query: str = "", *, server=None, group: str = "", gender: str = "",
              build: int | None = None, limit: int = 25, full: bool = False) -> dict:
    """Search vanilla + optional server add-on peds with full human-readable identities."""
    eff_build = build if build is not None else _profile_build(server)
    vrows = _vanilla_rows()
    all_peds: list[dict] = [describe_ped(nm, r, source="vanilla") for nm, r in vrows.items()]
    if server:
        addons = scan_addon_peds(server)
        for nm, info in addons.items():
            clean = {k: v for k, v in info.items() if k not in ("files", "pieces")}
            all_peds.append(clean)
    all_peds.sort(key=lambda r: (r["source"] == "vanilla", r["name"]))

    words = [w.lower() for w in query.split() if w.strip()]
    g_filter = group.strip().lower()
    gen_filter = gender.strip().lower()

    hits = []
    for p in all_peds:
        if eff_build is not None and p["build"] is not None and p["build"] > eff_build:
            continue
        if gen_filter and p["gender"] != gen_filter:
            continue
        if g_filter:
            hay_g = f"{p['group']} {p['category']} {p['ped_type']} {p['relationship']}".lower()
            if g_filter not in hay_g:
                continue
        if words:
            hay = " ".join(str(p.get(k) or "") for k in (
                "name", "who", "label", "category", "group", "ped_type", "voice", "relationship", "source",
            )).lower()
            if not all(w in hay for w in words):
                continue
        hits.append(p)

    shown = hits if full else hits[:max(1, limit)]
    compact = [
        {
            "name": p["name"],
            "who": p["who"],
            "gender": p["gender"],
            "category": p["category"],
            **({"ped_type": p["ped_type"]} if p["ped_type"] else {}),
            **({"voice": p["voice"]} if p["voice"] else {}),
            **({"walk": p["walk"]} if p["walk"] else {}),
            **({"build": p["build"]} if p["build"] is not None else {}),
            **({"source": p["source"]} if p["source"] != "vanilla" else {}),
        }
        for p in shown
    ]
    out: dict = {
        "ok": True,
        "total": len(hits),
        "shown": len(compact),
        **({"build": eff_build} if eff_build is not None else {}),
        "peds": compact,
    }
    if len(hits) > len(compact):
        out["not_shown"] = f"{len(hits) - len(compact)} more: add words, --full or --limit"
    return out


# ---- visual contact sheets -------------------------------------------------------------------------------------------------------------


def _pick_streamed_parts(ped_name: str, variant: int = 0) -> tuple[list[tuple[str, str]], list[tuple[str, str]]]:
    """Select one drawable + diffuse texture per slot for a streamed vanilla ped."""
    rows = vanilla._ask(
        "SELECT name, kind, at FROM files WHERE name LIKE ? AND kind IN ('ydd', 'ytd')",
        f"{ped_name.lower()}^%",
    )
    by_slot_ydd: dict[str, dict[int, tuple[str, str]]] = {}
    by_slot_ytd: dict[str, dict[int, list[tuple[str, str, str]]]] = {}
    for full_name, kind, at_path in rows:
        _, _, item = full_name.lower().rpartition("^")
        if kind == "ydd":
            m = _SLOT_PART_RX.match(item)
            if m:
                slot, idx = m.group(1).lower(), int(m.group(2))
                by_slot_ydd.setdefault(slot, {}).setdefault(idx, (item, at_path))
        elif kind == "ytd":
            m = _SLOT_TEX_RX.match(item)
            if m:
                slot, idx, letter = m.group(1).lower(), int(m.group(2)), m.group(3).lower()
                by_slot_ytd.setdefault(slot, {}).setdefault(idx, []).append((letter, item, at_path))

    ydds: list[tuple[str, str]] = []
    ytds: list[tuple[str, str]] = []
    for slot in _SLOTS:
        options = by_slot_ydd.get(slot)
        if not options:
            continue
        chosen_idx = variant if variant in options else min(options)
        ydds.append(options[chosen_idx])
        tex_opts = (by_slot_ytd.get(slot) or {}).get(chosen_idx)
        if tex_opts:
            tex_opts.sort(key=lambda t: t[0])
            _, t_item, t_at = tex_opts[0]
            ytds.append((t_item, t_at))
    return ydds, ytds


def _collect_addon_ped_assets(info: dict, variant: int) -> tuple[list[tuple[str, Path]], list[tuple[str, Path]]]:
    files = info.get("files") or {}
    pieces = info.get("pieces") or {}
    if ".ydd" in files:
        ydds = [(info["name"], Path(files[".ydd"]))]
        ytds = [(info["name"], Path(files[".ytd"]))] if ".ytd" in files else []
        return ydds, ytds
    by_slot_ydd: dict[str, dict[int, tuple[str, Path]]] = {}
    by_slot_ytd: dict[str, dict[int, list[tuple[str, str, Path]]]] = {}
    for key, pstr in pieces.items():
        if key.startswith("p/"):
            continue
        p = Path(pstr)
        stem = p.stem.lower()
        if p.suffix.lower() == ".ydd":
            m = _SLOT_PART_RX.match(stem)
            if m:
                by_slot_ydd.setdefault(m.group(1).lower(), {}).setdefault(int(m.group(2)), (stem, p))
        elif p.suffix.lower() == ".ytd":
            m = _SLOT_TEX_RX.match(stem)
            if m:
                by_slot_ytd.setdefault(m.group(1).lower(), {}).setdefault(int(m.group(2)), []).append((m.group(3).lower(), stem, p))
    ydds, ytds = [], []
    for slot in _SLOTS:
        opts = by_slot_ydd.get(slot)
        if not opts:
            continue
        idx = variant if variant in opts else min(opts)
        ydds.append(opts[idx])
        topts = (by_slot_ytd.get(slot) or {}).get(idx)
        if topts:
            topts.sort(key=lambda t: t[0])
            ytds.append((topts[0][1], topts[0][2]))
    return ydds, ytds


def view_peds(model_names: list[str], out_file, *, server=None, variant: int = 0,
              closeup: bool = False, size: int = 384) -> dict:
    """Render a labeled contact sheet PNG of 1 to 16 vanilla or add-on peds."""
    chosen = list(dict.fromkeys(m.strip() for m in model_names if m.strip()))[:16]
    if not chosen:
        raise ForgeError("no ped model names given", "fivemforge ped view s_m_y_cop_01 ig_bankman --out peds.png")

    vrows = _vanilla_rows()
    addons = scan_addon_peds(server) if server else {}
    need_vanilla = False
    resolved: list[dict] = []
    missing: list[str] = []
    fetch_paths: list[str] = []

    for raw in chosen:
        name = raw.lower()
        if name.startswith("0x") and vanilla.ready():
            try:
                known_names = vanilla.names(int(name, 16))
                if known_names:
                    name = known_names[0]["name"].lower()
            except ValueError:
                pass
        if name in addons and (addons[name].get("files") or addons[name].get("pieces")):
            info = addons[name]
            ydds, ytds = _collect_addon_ped_assets(info, variant)
            if ydds:
                resolved.append({"name": name, "info": info, "local_ydds": ydds, "local_ytds": ytds, "kind": info.get("kind", "packed")})
                continue
        if not vanilla.ready():
            need_vanilla = True
            missing.append(raw)
            continue
        pack_ydd = vanilla.file(name, "ydd")
        if pack_ydd:
            pack_ytd = vanilla.file(name, "ytd")
            fetch_paths.append(pack_ydd["at"])
            if pack_ytd:
                fetch_paths.append(pack_ytd["at"])
            resolved.append({
                "name": name,
                "info": describe_ped(name, vrows.get(name), source="vanilla"),
                "ydd_ats": [(name, pack_ydd["at"])],
                "ytd_ats": [(name, pack_ytd["at"])] if pack_ytd else [],
                "kind": "packed",
            })
            continue
        s_ydds, s_ytds = _pick_streamed_parts(name, variant)
        if s_ydds:
            fetch_paths += [at for _, at in s_ydds] + [at for _, at in s_ytds]
            resolved.append({
                "name": name,
                "info": describe_ped(name, vrows.get(name), source="vanilla"),
                "ydd_ats": s_ydds,
                "ytd_ats": s_ytds,
                "kind": "streamed",
            })
        else:
            missing.append(raw)

    if not resolved:
        if need_vanilla:
            raise ForgeError("the game is not indexed yet", "about a minute, reads your GTA V Legacy without changing it", next="fivemforge vanilla index")
        raise ForgeError(f"none of {', '.join(missing)} could be resolved to ped models", "check names with `fivemforge ped find <words>`")

    got = place.fetch(list(dict.fromkeys(fetch_paths))) if fetch_paths else {}
    out_path = Path(out_file).resolve()
    if out_path.suffix.lower() != ".png":
        out_path = out_path / "peds_sheet.png"

    with tempfile.TemporaryDirectory(prefix="forge-pedsheet-") as td:
        tmp = Path(td)
        textures = tmp / "textures"
        textures.mkdir()
        render_items = []
        jobs_ydd = []
        jobs_ytd = []

        for entry in resolved:
            pdir = tmp / entry["name"]
            pdir.mkdir(exist_ok=True)
            ptex = pdir / "textures"
            ptex.mkdir(exist_ok=True)
            xml_files = []
            if "local_ydds" in entry:
                for stem, path in entry["local_ydds"]:
                    xname = f"{stem}.ydd.xml"
                    jobs_ydd.append((path, pdir / xname))
                    xml_files.append(xname)
                for stem, path in entry["local_ytds"]:
                    jobs_ytd.append((path, ptex / f"{stem}.ytd.xml"))
            else:
                for stem, at in entry["ydd_ats"]:
                    p = got.get(at)
                    if not p:
                        continue
                    xname = f"{stem}.ydd.xml"
                    jobs_ydd.append((p, pdir / xname))
                    xml_files.append(xname)
                for stem, at in entry["ytd_ats"]:
                    p = got.get(at)
                    if p:
                        jobs_ytd.append((p, ptex / f"{stem}.ytd.xml"))
            if not xml_files:
                missing.append(entry["name"])
                continue
            render_items.append({
                "name": entry["name"],
                "who": entry["info"]["who"],
                "dir": str(pdir),
                "textures": str(ptex),
                "files": xml_files,
                "variant": int(variant),
                "kind": entry["kind"],
            })

        if not render_items:
            raise ForgeError("no ped geometry could be extracted", "check that GTA V Legacy is indexed and accessible")

        with ThreadPoolExecutor(4) as pool:
            list(pool.map(lambda j: rage.to_xml(j[0], j[1]), jobs_ydd))
            list(pool.map(lambda j: rage.to_xml(j[0], j[1]), jobs_ytd))
        for item in render_items:
            ptex = Path(item["textures"])
            for d in sorted(Path(item["dir"]).rglob("*.dds"), key=lambda x: "game" in x.parts):
                if d.parent != ptex:
                    dest = ptex / d.name
                    if not dest.exists():
                        shutil.copyfile(d, dest)

        res = blend.run("ped_sheet.py", {
            "folder": str(tmp),
            "models": render_items,
            "out": str(out_path),
            "size": max(192, min(int(size), 768)),
            "closeup": bool(closeup),
        })

    sizes = res.get("sizes") or {}
    return {
        "ok": True,
        "sheet": str(out_path),
        "count": res.get("count", len(render_items)),
        "peds": [
            {"name": it["name"], "who": it["who"], "kind": it["kind"], "size_m": sizes.get(it["name"])}
            for it in render_items
        ],
        **({"missing": missing} if missing else {}),
        "note": "single-outfit front 3/4 view (packed peds filtered to one drawable per slot); lighting differs in game",
    }


# ---- server NPC ped scanner ------------------------------------------------------------------------------------------------------------

_CREATE_PED_RX = re.compile(
    r"""\bCreatePed(?:InsideVehicle)?\s*\([^,\n]+,\s*(?:[^,\n]+,\s*)?(?:`([a-zA-Z0-9_]+)`|['"]([a-zA-Z0-9_]+)['"])"""
)
_CFG_PED_RX = re.compile(
    r"""\b(?:pedModel|TellerModel|npcModel|ped_model|Driver|PedPresets|model|ped)\s*=\s*(?:`([a-zA-Z0-9_]+)`|['"]([a-zA-Z0-9_]+)['"])""",
    re.I,
)
_QUOTED_PED_RX = re.compile(r"""(?:`([a-zA-Z0-9_]+)`|['"]([a-zA-Z0-9_]+)['"])""")
_VEC_RX = re.compile(r"""\b(?:vec|vector)[34]\s*\(\s*(-?\d+(?:\.\d+)?)\s*,\s*(-?\d+(?:\.\d+)?)\s*,\s*(-?\d+(?:\.\d+)?)""")
_SCENARIO_RX = re.compile(r"""['"]((?:WORLD|PROP)_[A-Z0-9_]+)['"]""")
_SCRIPT_EXTS = {".lua", ".js", ".ts", ".json"}


def _is_encrypted_lua(path: Path) -> bool:
    try:
        return path.read_bytes()[:4] == b"FXAP"
    except OSError:
        return True


def scan_server_peds(server_path, query: str = "", *, build: int | None = None,
                     out=None, item_range: str | None = None, limit: int = 30, full: bool = False) -> dict:
    """Scan server scripts for spawned/configured ped models, resolve identities and check validity."""
    server, res_root, profile = _root_and_profile(server_path)
    eff_build = build if build is not None else _profile_build(server)
    vrows = _vanilla_rows()
    addons = scan_addon_peds(server)
    resources = _filtered_resources(server, res_root, profile)

    refs: list[dict] = []
    seen_ref: set[tuple[str, str, int]] = set()
    by_model: dict[str, list[dict]] = {}

    for res in resources:
        for rel in res.files:
            parts = set(rel.replace("\\", "/").split("/"))
            if parts & _SKIP_DIRS:
                continue
            p = res.path / rel
            if p.suffix.lower() not in _SCRIPT_EXTS or not p.is_file() or _is_encrypted_lua(p):
                continue
            text = read_text(p)
            if not text or len(text) > 2_000_000:
                continue
            lines = text.splitlines()
            for idx, raw in enumerate(lines):
                stripped = raw.lstrip()
                if stripped.startswith(("--", "//")):
                    continue
                found_names: list[tuple[str, str]] = []
                for m in _CREATE_PED_RX.finditer(raw):
                    nm = (m.group(1) or m.group(2) or "").lower()
                    if nm and (nm in vrows or nm in addons or _PED_PREFIX_RX.match(nm)):
                        found_names.append((nm, "CreatePed"))
                for m in _CFG_PED_RX.finditer(raw):
                    nm = (m.group(1) or m.group(2) or "").lower()
                    if nm and (nm in vrows or nm in addons or _PED_PREFIX_RX.match(nm)):
                        found_names.append((nm, "config"))
                # Also catch ped arrays on lines mentioning Models/PedPresets/peds
                if not found_names and re.search(r"\b(?:Models|PedPresets|pedModels|npcModels|peds)\b", raw, re.I):
                    for m in _QUOTED_PED_RX.finditer(raw):
                        nm = (m.group(1) or m.group(2) or "").lower()
                        if nm and (nm in vrows or nm in addons or _PED_PREFIX_RX.match(nm)):
                            found_names.append((nm, "list"))
                if not found_names:
                    continue
                window = "\n".join(lines[max(0, idx - 1):min(len(lines), idx + 2)])
                vm = _VEC_RX.search(window)
                coords = [round(float(vm.group(1)), 2), round(float(vm.group(2)), 2), round(float(vm.group(3)), 2)] if vm else None
                sm = _SCENARIO_RX.search(window)
                scenario = sm.group(1) if sm else None
                rel_key = f"{res.name}/{rel}"
                for nm, via in dict.fromkeys(found_names):
                    rk = (nm, rel_key, idx + 1)
                    if rk in seen_ref:
                        continue
                    seen_ref.add(rk)
                    if nm in addons:
                        info = addons[nm]
                        valid, issue = True, None
                    elif nm in vrows:
                        info = describe_ped(nm, vrows[nm], source="vanilla")
                        if eff_build is not None and info["build"] is not None and info["build"] > eff_build:
                            valid, issue = False, f"requires build {info['build']} > server build {eff_build}"
                        else:
                            valid, issue = True, None
                    else:
                        info = describe_ped(nm, None, source="unknown")
                        valid, issue = False, "unknown ped model"
                    entry = {
                        "model": nm,
                        "who": info["who"],
                        "gender": info["gender"],
                        "category": info["category"],
                        "source": info["source"],
                        "valid": valid,
                        **({"issue": issue} if issue else {}),
                        "resource": res.name,
                        "at": f"{rel_key}:{idx + 1}",
                        "via": via,
                        **({"coords": coords} if coords else {}),
                        **({"scenario": scenario} if scenario else {}),
                    }
                    refs.append(entry)
                    by_model.setdefault(nm, []).append(entry)

    words = [w.lower() for w in query.split() if w.strip()]
    if words:
        refs = [
            r for r in refs
            if all(w in json.dumps(r).lower() for w in words)
        ]
        by_model = {k: [r for r in v if r in refs] for k, v in by_model.items()}
        by_model = {k: v for k, v in by_model.items() if v}

    unique_rows = []
    for nm in sorted(by_model):
        sample = by_model[nm][0]
        unique_rows.append({
            "model": nm,
            "who": sample["who"],
            "gender": sample["gender"],
            "category": sample["category"],
            "source": sample["source"],
            "valid": sample["valid"],
            **({"issue": sample["issue"]} if sample.get("issue") else {}),
            "count": len(by_model[nm]),
            "resources": sorted({r["resource"] for r in by_model[nm]})[:5],
        })

    if out:
        from . import catalog as cloth_cat
        valid_models = [r["model"] for r in unique_rows if r["valid"]]
        lo, hi = cloth_cat._parse_range(item_range, len(valid_models))
        slice_models = valid_models[lo:hi][:16]
        return view_peds(slice_models, out, server=server)

    counts = {
        "unique_peds": len(unique_rows),
        "references": len(refs),
        "unknown_peds": sum(1 for r in unique_rows if not r["valid"]),
        "addon_peds": sum(1 for r in unique_rows if r["source"] not in ("vanilla", "unknown")),
    }
    shown = unique_rows if full else unique_rows[:max(1, limit)]
    out_d: dict = {
        "ok": counts["unknown_peds"] == 0,
        **({"build": eff_build} if eff_build is not None else {}),
        "counts": counts,
        "peds": shown,
    }
    if len(unique_rows) > len(shown):
        out_d["not_shown"] = f"{len(unique_rows) - len(shown)} more: add words, --full or --limit"
    return out_d
