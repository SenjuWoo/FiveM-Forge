"""What the rules for maps are called and why they matter, and one finding of them."""
from __future__ import annotations

from dataclasses import dataclass

RULES = {
    "MAP-READ": ("error", "A map file cannot be read", "The game skips it or crashes on it."),
    "MAP-FIELD": ("error", "The XML of a map has an unknown field or value",
                  "Converters do not complain: the field gets its default, a collision flag list with one wrong name becomes empty."),
    "YTYP-NAME": ("info", "The name inside a ytyp with props differs from its file name",
                  "Tools write both equal. Prop packs with two names are in use, so look here only when the props of this file do not appear."),
    "MAP-NAME": ("error", "The name inside the ytyp of an interior differs from its file name",
                 "The game finds the file by the one and registers the other."),
    "YMAP-NAME": ("info", "The name inside a ymap differs from its file name",
                  "Renamed maps are in use and load: the file name counts. Look here only when nothing of this map appears."),
    "MAP-ROTATION": ("error", "A rotation that is no unit quaternion", "The model appears stretched or not at all."),
    "MAP-EXTENTS": ("error", "Entities lie outside the streaming extents of their ymap",
                    "They appear late or never, because the map is loaded by that box."),
    "MAP-HIERARCHY": ("error", "A LOD link between entities points nowhere", "The game reads an entity that does not exist."),
    "MAP-ORPHAN": ("info", "An entity without a parent is marked as if it had one",
                   "No game file does this; published maps do, and show their props. LODTYPES_DEPTH_ORPHANHD is the level for it."),
    "MAP-CONTENT": ("warning", "contentFlags do not match what is in the ymap", "The game uses them to decide when to load the map."),
    "MAP-MODEL": ("warning", "A placed model that is neither in the game nor on this server", "Nothing appears and nothing is logged."),
    "MAP-DOUBLE": ("info", "The same model twice at the same spot", "It costs twice, flickers, and doors in it cannot be controlled."),
    "MAP-MANIFEST": ("error", "The manifest lacks a line that maps need",
                     "Without this_is_a_map new maps and collision are not registered; without DLC_ITYP_REQUEST "
                     "or an entry in _manifest.ymf the models of a ytyp do not exist."),
    "MAP-PROXY": ("warning", "INTERIOR_PROXY_ORDER_FILE is obsolete",
                  "OneSync names interiors by location. Wrong lists cause odd crashes; Cfx advises to ship none."),
    "MAP-TWIN": ("warning", "A game map is changed that has a newer copy with a prefix (hei_, lr_, apa_ ...)",
                 "The game uses the newest copy. FiveM adds a streamed older one to it, it does not take its place."),
    "MAP-SIZE": ("warning", "A streamed file is too large", "The server warns above 16 MiB of memory: it stutters on every load. Near 48 models go missing and clients crash."),
    "MLO-LIMBO": ("error", "Room 0 of an interior is not limbo", "Room 0 stands for the outside. A real room there is never drawn right."),
    "MLO-ROOM": ("error", "Entities of an interior belong to no room, or to several", "They are invisible or flicker."),
    "MLO-INDEX": ("error", "An index in an interior points at nothing", "The game crashes or drops the interior."),
    "MLO-PORTAL": ("error", "A portal that cannot work", "Rooms behind it stay black, or are drawn from one side only."),
    "MLO-PORTALCOUNT": ("warning", "portalCount of a room is wrong", "The game's own files always hold the real number."),
    "MLO-EXITS": ("info", "numExitPortals of an interior is not the number of portals to the outside",
                  "The game's own files always hold it. Many published interiors leave 0 and still work."),
    "MLO-SET": ("error", "locations and entities of an entity set differ in number", "The game reads behind the end of the list."),
    "MLO-UNREACHED": ("info", "A room without any portal", "It is only drawn while the camera is inside it, and its lights leak."),
    "MLO-INSTANCE": ("error", "An interior is placed wrongly", "A ymap holds one interior and says so with 8 in contentFlags."),
    "MLO-COLLISION": ("error", "Collision and rooms of an interior do not match",
                      "The room number in the floor tells the game in which room somebody stands. Without collision players fall through."),
    "MLO-FLOOR": ("warning", "A room or a doorway of an interior without a floor",
                  "Players fall, or count as outside and see the room disappear. Of 435 rooms of the game two have no floor with their number, of 267 "
                  "doorways one has a hole between two floors."),
    "MLO-BUDGET": ("info", "An interior is heavier than nearly all of the game's own", "Frame rate and memory in it will suffer."),
    "MLO-ENHANCED": ("warning", "A new interior in a resource crashes the Enhanced client",
                     "Reproduced by several people and open: github.com/citizenfx/rfc/discussions/457. Replacing an interior the game has works, and "
                     "so does the shell as a prop."),
    "COL-ROOT": ("error", "A collision file whose root is no composite", "The game expects a composite in every map ybn."),
    "COL-FLAGS": ("error", "A collision part with no flags", "Nothing collides with it."),
    "COL-SIZE": ("info", "One collision mesh is very large",
                 "Every contact near it is tested against far more triangles than in the game's own files."),
    "MAP-OCCLUDER": ("warning", "An occluder stands in an interior", "The game does not draw what lies behind it: walls and furniture vanish while the camera turns."),
    "MAP-FAR": ("warning", "An object of a game map was taken away and its far model was not",
                "From a distance it still stands there, or its far model never goes away near by."),
    "COL-HI": ("warning", "A collision of the game is changed in one detail level only",
               "The game keeps x.ybn and hi@x.ybn: what is open in one and solid in the other stops people or bullets at nothing."),
    "COL-DOOR": ("warning", "Something solid stands in a doorway to the outside", "The opening is seen, and nobody gets through."),
    "MLO-GAP": ("warning", "The shell of an interior is not closed", "Through the gap one sees the sky, the sea or the inside of other buildings."),
    "MLO-ROOMBUDGET": ("info", "A room is heavier than nine of ten rooms of the game", "Everything of a room is drawn as soon as one sees into it."),
}

SUNK = -500.0  # editors put what they cannot delete far below the map


@dataclass
class Finding:
    rule: str
    file: str
    message: str
    fix: str = ""
    grade: str = ""   # when this one is worse than its rule usually is

    @property
    def level(self) -> str:
        return self.grade or RULES[self.rule][0]


def some(rows, n: int = 4) -> str:
    rows = [str(r) for r in rows]
    return ", ".join(rows[:n]) + (f" and {len(rows) - n} more" if len(rows) > n else "")


def spot(p) -> str:
    return "[" + ", ".join(f"{c:.1f}" for c in p[:3]) + "]"
