"""What can be wrong with clothing, tattoos and peds: id -> (level, summary, why). Apart from check.py so that listing the rules stays instant."""

RULES = {
    "CLOTH-NAME": (
        "error",
        "A streamed clothing file with a name the game does not look for",
        "The game asks for <ped>_<collection>^jbib_003_u.ydd and nothing else. A wrong prefix, number or suffix makes the item invisible "
        "or untextured.",
    ),
    "CLOTH-MISSING": (
        "error",
        "The variation file promises a model or texture that is not there",
        "A missing model is an invisible item, a missing texture is black or keeps the one before it.",
    ),
    "CLOTH-EXTRA": (
        "warning",
        "A streamed file the variation file does not count",
        "Drawables and textures beyond the counts in the .ymt can never be selected; the file is only downloaded.",
    ),
    "CLOTH-RACE": (
        "error",
        "Model and texture disagree about skin",
        "_r models (skin of the player's own colour) load _whi textures, _u models load _uni. The .ymt has to say the same (propMask 17 and 1).",
    ),
    "CLOTH-LIMIT": (
        "error",
        "More than 255 drawables of a component, or props, in one collection",
        "The counts are one byte. Numbers above 254 do not load; split the collection.",
    ),
    "CLOTH-REGISTER": (
        "error",
        "The collection is not registered",
        "A collection exists for the game through its shop metadata: data_file 'SHOP_PED_APPAREL_META_FILE', with fullDlcName equal to the "
        "name of the .ymt.",
    ),
    "CLOTH-CREATURE": (
        "error",
        "Heels or hair-pressing hats without creature metadata",
        "The height and hair values in the .ymt do nothing until a creature metadata file, named in the shop metadata, lists the items.",
    ),
    "CLOTH-ALTERNATE": (
        "warning",
        "Alternate models and their metadata disagree",
        "The .ymt counts the _1, _2 models; first person models also need an entry in the first person file.",
    ),
    "CLOTH-COLLISION": (
        "error",
        "Two resources ship the same collection",
        "Only one of the two variation files is loaded; the items of the other one are gone.",
    ),
    "CLOTH-ENHANCED-HATS": (
        "warning",
        "Add-on hats on GTA V Enhanced",
        "The Enhanced game already holds 255 hats and breaks above that (reported, FiveM RFC 717, December 2026).",
    ),
    "CLOTH-ESCROW": ("info", "Files protected by Asset Escrow", "Their content cannot be checked, converted or merged."),
    "CLOTH-FILE": (
        "error",
        "A file that is not the game resource its name says",
        "Damaged, a Git LFS pointer or another format under a clothing name.",
    ),
    "CLOTH-EDITION": (
        "error",
        "Files of the wrong edition of the game",
        "Legacy reads stream/, Enhanced reads stream_enhanced/ when it exists, and nothing else then. Each needs its own complete set of files.",
    ),
    "CLOTH-LOD": (
        "warning",
        "A level of detail is missing",
        "Without High the item is invisible up close, without Medium and Low it disappears or stays expensive at a distance.",
    ),
    "CLOTH-SHADER": ("error", "A shader that is not for peds", "World shaders are invisible or unlit on a ped."),
    "CLOTH-HAIR": (
        "warning",
        "Strands of hair in the head",
        "The game draws ped_hair_spiked as solid blocks there: none of its own heads has it. Brows and stubble are painted into the face, hair "
        "is the component hair, a long beard is berd, lashes are teef with ped_hair_cutout_alpha.",
    ),
    "CLOTH-RIG": (
        "error",
        "The model is not bound to the ped skeleton",
        "Components follow the body through weights on the 128 bones of the freemode skeleton. Without them the item stands still in the air.",
    ),
    "CLOTH-WEIGHTS": (
        "warning",
        "Nearly all weight sits on one bone",
        "The garment moves as one stiff piece and the body comes through. Transfer the weights from a similar item.",
    ),
    "CLOTH-PLACE": (
        "error",
        "The model is not where the body is",
        "Components are modelled in metres on the standing body, soles at -1.0, front towards -Y; props relative to their bone.",
    ),
    "CLOTH-COLOUR": (
        "warning",
        "White vertex colours",
        "White in the first layer glows, white in the second makes the garment look wet and wave in the wind.",
    ),
    "CLOTH-HEAVY": (
        "warning",
        "A heavy model",
        "Up to 32 players stand around one another. The line is what 99 of 100 of the game's own items of that slot stay below.",
    ),
    "CLOTH-HEELS": (
        "warning",
        "A heeled shoe without weight on the heel bones",
        "The height only works on EO_L_Foot, EO_L_Toe, EO_R_Foot and EO_R_Toe.",
    ),
    "TATTOO-FILE": (
        "error",
        "An overlay or tattoo shop file the game cannot read",
        "A broken file takes every tattoo of the pack with it, without a message in the console.",
    ),
    "TATTOO-REGISTER": (
        "error",
        "The overlay file is not registered",
        "Tattoos exist for the game through data_file 'PED_OVERLAY_FILE'; the file also has to be in files{}.",
    ),
    "TATTOO-TEXTURE": (
        "warning",
        "A tattoo without its texture",
        "The preset names a texture dictionary (txdHash) and a texture in it (txtHash). When one is missing nothing is printed, and "
        "nothing is reported.",
    ),
    "TATTOO-ZONE": (
        "error",
        "A tattoo on a body part that does not exist",
        "The zone picks the strip of the body: ZONE_TORSO, ZONE_HEAD, ZONE_LEFT_ARM, ZONE_RIGHT_ARM, ZONE_LEFT_LEG, ZONE_RIGHT_LEG.",
    ),
    "TATTOO-PLACE": (
        "warning",
        "A tattoo that lies beside the body",
        "uvPos is the middle of the picture on the zone, from 0 to 1; scale is half its size on the same measure.",
    ),
    "TATTOO-TWICE": (
        "error",
        "A tattoo name or collection that exists twice",
        "Scripts apply a tattoo by the hash of collection and name. With two of a kind one of them can never be seen.",
    ),
    "TATTOO-SHOP": (
        "warning",
        "A tattoo shop entry that sells nothing",
        "The shop list names a preset the overlay file does not have, or gives one id to two entries.",
    ),
    "TATTOO-IMAGE": (
        "warning",
        "A tattoo picture the game handles badly",
        "Tattoos are square, 512x512 in the game itself, and transparent where skin should show.",
    ),
    "PED-FILE": ("error", "A ped file the game cannot read", "Damaged, for the other edition of the game, or not what its name says."),
    "PED-REGISTER": (
        "error",
        "The peds.meta is not registered",
        "A new ped model exists for the game through data_file 'PED_METADATA_FILE'; the file also has to be in files{}.",
    ),
    "PED-MISSING": (
        "error",
        "Files of a ped are missing",
        "A ped needs name.yft (skeleton and physics), name.ymt (which items exist) and its models and textures.",
    ),
    "PED-KIND": (
        "error",
        "Packed and streamed ped mixed up",
        "IsStreamedGfx tells the game where the models are: true for one file per item (name^uppr_000_u.ydd), false for all in name.ydd.",
    ),
    "PED-PROPS": (
        "warning",
        "Props of a ped do not match its entry",
        "PropsName is the name of the prop files, usually name_p, or null when there are none.",
    ),
    "PED-HEAD": (
        "error",
        "The head of a ped is not built like a head",
        "In the game every ped has a head, and the skeleton of the .yft stands in it once more; that of a person is called head_000_r. Without it clients near the ped "
        "get an exception.",
    ),
    "PED-VARIATION": (
        "warning",
        "The .ymt of a ped promises items that do not exist",
        "The game picks items at random from the .ymt; a missing one is a hole in the body or a black part.",
    ),
    "PED-TWICE": ("error", "Two resources add the same ped model", "Only one of them is used, and which one depends on the start order."),
    "PED-POOL": ("warning", "Many add-on peds on GTA V Enhanced", "Clients crash from the sixth add-on ped on unless server.cfg raises the pool."),
    "CLOTH-TEXTURE": (
        "warning",
        "A texture the game handles badly",
        "Sides must be powers of two, with mips down to a short side of 4 and block compression. 99 of 100 textures of the game's own "
        "clothing are 512x512 or smaller.",
    ),
}
