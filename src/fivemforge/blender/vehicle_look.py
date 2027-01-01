"""Game materials for the materials of a model, and the textures they need."""

import math
import re

import bpy
import numpy as np
from vehicle_base import NAME, args, decided, index, link, notes, save, select
from vehicle_what import looks

SPECMAP = "vehicle_generic_smallspecmap"  # plain white: as shiny as it gets
PLATE = {
    "PlateBgSampler": "plate01",
    "PlateBgBumpSampler": "plate01_n",
    "FontSampler": "vehicle_generic_plate_font",
    "FontNormalSampler": "vehicle_generic_plate_font_n",
}
TYRE = {"DiffuseSampler": "vehicle_generic_tyrewallblack", "BumpSampler": "vehicle_generic_tyrewall_normal", "SpecSampler": "vehicle_generic_tyrewall_spec"}


def shine(rough, metal, painted=False):
    """(strength, sharpness, fresnel) of a surface, in the range of the game's own small specular maps: plastic .22 .49 .15, carbon .35 .80 .13,
    chrome .78 .73 .92. `painted`: a rim, whose colour the player picks, or a lamp: no mirror."""
    mirror = metal * (0 * rough if painted else smooth(rough))
    return 0.08 + 0.45 * (1 - rough) + 0.4 * metal - 0.1 * mirror, np.maximum(0.15, 1 - 0.95 * rough), 0.12 + 0.3 * metal + 0.5 * mirror


def smooth(rough):
    """How much of a mirror a metal is: 1 up to a roughness of .35, 0 from .75."""
    return np.clip((0.75 - rough) / 0.4, 0, 1)


def under_metal(colour, rough, metal):
    """The colour of metal as the game has it: a mirror has nearly none of its own (chrome 8 8 8 of 255), or it looks like white plastic in the sun.
    What is rough keeps its colour, and so do gold, brass and copper: the mirror of the game is always white."""
    grey = np.clip((colour.min(-1, keepdims=True) / np.maximum(colour.max(-1, keepdims=True), 1e-4) - 0.6) / 0.3, 0, 1)
    return colour * (1 - 0.995 * metal * grey * smooth(rough))


class Materials:
    """Game materials on demand. Flat colours share one small texture; own images are written as PNG and encoded later."""

    def __init__(self, s, name=NAME, file=None):
        self.s, self.name, self.file, self.made, self.cells, self.files, self.images = s, name, str(file or args.get("file")), {}, {}, {}, {}
        self.cell((0.012, 0.015, 0.018), 0.3)  # 0: dark glass of the far levels

    def cell(self, colour, rough=0.6, metal=0.0, painted=False):
        if not painted:
            colour = under_metal(np.array(colour[:3], float), rough, metal)
        key = (*(round(float(c), 3) for c in colour), round(rough * 4) / 4, round(metal * 2) / 2, painted)
        if key not in self.cells:
            if len(self.cells) == 64:
                key = min(self.cells, key=lambda k: sum((a - b) ** 2 for a, b in zip(k, key)))
            else:
                self.cells[key] = len(self.cells)
        return self.cells[key]

    def named(self, name):
        # not by its name: a model that comes out of the game brings pictures with the same names along
        img = next((i for i in bpy.data.images if i.filepath == f"//{name}.dds"), None)
        if img is None:
            img = bpy.data.images.new(name, 4, 4)
            img.source, img.filepath = "FILE", f"//{name}.dds"  # Sollumz takes the texture name from the file name, not from the image name
        return img

    def add(self, name, data, normal=False):
        """Write a texture once; the packer needs to know its kind."""
        if name not in self.files:
            save(name, data)
            self.files[name] = {
                "file": f"{name}.png",
                "size": (data.shape[1], data.shape[0]),
                "normal": normal,
                "alpha": bool(not normal and data[..., 3].min() < 0.9),
            }
        return name

    def read(self, img, size):
        """The pixels of an image at this size."""
        c = img.copy()
        if tuple(c.size) != size:
            c.scale(*size)
        a = np.empty(size[0] * size[1] * 4, np.float32)
        c.pixels.foreach_get(a)
        bpy.data.images.remove(c)
        return a.reshape(size[1], size[0], 4)

    def own(self, img, use="", metal=None, painted=False):
        """Name of the texture made from an image of the model. use: n = bumps, s = shine out of roughness (green) and metalness (blue).
        metal: the image with both, for a picture of colours."""
        both = self.file.lower().endswith((".glb", ".gltf"))  # only glTF keeps metalness in the same picture
        metal = metal if metal and metal.size[0] and both else None
        key = (img.name, use, metal and metal.name, painted)
        if key not in self.images:
            stem = re.sub(r"[^a-z0-9]+", "_", re.sub(r"\.\w{2,4}$", "", img.name.lower())).strip("_")[:24] or "texture"
            name = f"{self.name}_{stem}" + (f"_{use}" if use and not stem.endswith("_" + use) else "")
            while name in self.files:
                name += "x"
            w, h = img.size
            if not w:
                notes.append(f"image {img.name} is missing next to the model: its surface is grey")
                return None
            size = tuple(max(4, min(args["texture"], 2 ** round(math.log2(max(x, 4))))) for x in (w, h))
            a = self.read(img, size)
            if metal:
                m = self.read(metal, size)
                a[..., :3] = under_metal(a[..., :3] ** 2.2, m[..., 1:2], m[..., 2:3]) ** (1 / 2.2)
            if use == "n":
                a[..., 3] = 1
                if not args.get("directx"):
                    a[..., 1] = 1 - a[..., 1]  # model files have green up, the game has it down
            elif use == "s":
                a[..., :3] = np.stack(shine(a[..., 1], a[..., 2] if both else 0 * a[..., 2], painted), -1)
                a[..., 3] = 1
            self.images[key] = self.add(name, a, use == "n")
        return self.images[key]

    def get(self, cls, slot, far=False):
        """(material, how its first UV map is made: 'own', a palette cell number, 'metres', 'shut', 'pane', 'tyre', 'dials' or 'plate')."""
        if far and cls == "glass":
            return self.shader("plain", 0, "VEHICLE_MESH", "DEFAULT", {"DiffuseSampler": self.palette(), "BumpSampler": self.flat()}), 0
        key = (cls, slot, far and cls == "tire")
        if key not in self.made:
            self.made[key] = self.make(cls, slot, far)
        return self.made[key]

    def make(self, cls, slot, far=False):
        look = looks(self.s)[slot]
        if cls in ("glass", "inner", "cover"):
            shader = "VEHICLE_VEHGLASS" + "_INNER" * (cls == "inner")
            return self.shader(cls, slot, shader, None, {"DiffuseSampler": "vehicle_generic_glasswindows2"}), "pane"
        if cls == "plate":
            return self.shader(cls, slot, "VEHICLE_LICENSEPLATE", None, PLATE), "plate"
        if cls == "dials" and args.get("dials"):
            return self.dials(slot), "dials"
        if cls == "shut":  # the frame around a door, in the colour of the car
            textures = {"DiffuseSampler": "vehicle_generic_doorshut", "BumpSampler": "vehicle_generic_doorshut_normal"}
            return self.shader(cls, slot, "VEHICLE_SHUTS", "PRIMARY", textures), "shut"
        if cls in ("paint", "paint2"):
            grey = look.base is not None and self.greyish(look.base)
            tex = self.own(look.base) if grey else None
            if look.base and not grey:
                notes.append(f"the picture of material {self.s.materials[slot].name!r} was left out: the paint colour replaces it")
            layer = "PRIMARY" if cls == "paint" else "SECONDARY"
            textures = {"DiffuseSampler": tex or SPECMAP, "SpecSampler": "vehicle_generic_alloy_silver_spec"}
            return self.shader(cls, slot, "VEHICLE_PAINT1", layer, textures), "own" if tex else "metres"
        if cls == "tire" and not far and not look.base and max(look.colour) < 0.2:  # black rubber without a picture: that of the game
            return self.shader(cls, slot, "VEHICLE_TIRE", "DEFAULT", TYRE), "tyre"
        painted = cls in ("rim", "light")  # a dark mirror would be a black rim in every colour, and a lamp that never shines
        tex = self.own(look.base, "", None if painted or not look.metal else look.shine) if look.base else None
        way = "own" if tex else self.cell(look.colour, look.rough, look.metal, painted)
        if cls == "light":
            return self.shader(cls, slot, "VEHICLE_LIGHTSEMISSIVE", None, {"DiffuseSampler": tex or self.palette()}), way
        bump = self.own(look.normal, "n") if look.normal and tex else None
        textures = {"DiffuseSampler": tex or self.palette(), "SpecSampler": self.spec(look, painted) if tex else self.palette("_s")}
        shader, layer = "VEHICLE_MESH", "DEFAULT"
        if cls in ("interior", "dials"):
            shader = "VEHICLE_INTERIOR" if bump else "VEHICLE_INTERIOR2"  # the second has no place for bumps
        elif cls == "badge":
            shader = "VEHICLE_BADGES"
        elif cls in ("tire", "rim"):
            shader, layer = "VEHICLE_TIRE", "WHEEL" if cls == "rim" else "DEFAULT"
        if shader != "VEHICLE_INTERIOR2":
            textures["BumpSampler"] = bump or self.flat()
        return self.shader(cls, slot, shader, layer, textures), way

    def dials(self, slot):
        """The game draws the moving gauges into the texture of this name when dashboardType names the same style."""
        style = args["dials"]
        w, h = style["size"]
        dark = np.full((h, w, 4), 0.03, np.float32)
        dark[..., 3] = 1
        self.add(style["texture"], dark)
        decided["gauges"] = f"style {style['style']}: {style['words']}"
        return self.shader("dials", slot, "VEHICLE_DASH_EMISSIVE", "DEFAULT", {"DiffuseSampler": style["texture"], "SpecSampler": "black"})

    def spec(self, look, painted=False):
        """Shine of a surface with a picture of its own: from its roughness image, else one value for all of it."""
        if look.shine and (name := self.own(look.shine, "s", None, painted)):
            return name
        rough, metal = round(look.rough * 4) / 4, round(look.metal * 2) / 2
        a = np.ones((4, 4, 4), np.float32)
        a[..., :3] = shine(rough, metal, painted)
        return self.add(f"{self.name}_s{int(rough * 4)}{int(metal * 2)}{'p' * painted}", a)

    def greyish(self, img):
        a = np.empty(img.size[0] * img.size[1] * 4, np.float32)
        img.pixels.foreach_get(a)
        a = a.reshape(-1, 4)[::97, :3]
        return len(a) > 0 and a.mean() > 0.55 and np.ptp(a, axis=1).mean() < 0.08

    def palette(self, use=""):
        return f"{self.name}_colours{use}"

    def flat(self):
        return self.add(f"{self.name}_flat_n", np.tile(np.array([0.5, 0.5, 1, 1], np.float32), (16, 16, 1)), True)

    def shader(self, cls, slot, shader, layer, textures):
        key = (shader, layer, tuple(sorted(textures.items())))
        if key in self.made:
            return self.made[key]
        me = bpy.data.meshes.new("t")
        me.from_pydata([(0, 0, 0), (1, 0, 0), (0, 1, 0)], [], [(0, 1, 2)])
        o = link("t", me)
        select(o)
        bpy.ops.sollumz.createshadermaterial(shader_index=index(bpy.context.window_manager.sz_shader_materials, shader))
        m = me.materials[0]
        m.name = f"{cls}_{slot}"
        if layer:
            m.sz_paint_layer = layer
        dirt = "vehicle_genericmud_car"
        if "GLASS" in shader or "LIGHTS" in shader:
            dirt = "vehicle_generic_glassdirt"
        elif "TIRE" in shader:
            dirt = "vehicle_generic_tyrewall_dirt"
        for n in m.node_tree.nodes:
            if n.type == "TEX_IMAGE":
                name = textures.get(n.name) or {"SpecSampler": SPECMAP, "DirtSampler": dirt}.get(n.name)
                if name:
                    n.image = self.named(name)
                    n.texture_properties.embedded = False
        bpy.data.objects.remove(o)
        self.made[key] = m
        return m

    def finish(self):
        """The two shared textures: colours, and the shine that belongs to them."""
        colours, spec = np.zeros((2, 128, 128, 4), np.float32)
        colours[..., 3] = spec[..., 3] = 1
        for (*c, rough, metal, painted), i in self.cells.items():
            at = np.s_[(i // 8) * 16 : (i // 8) * 16 + 16, (i % 8) * 16 : (i % 8) * 16 + 16, :3]
            colours[at] = [x * 12.92 if x < 0.0031308 else 1.055 * x ** (1 / 2.4) - 0.055 for x in c]
            spec[at] = shine(rough, metal, painted)
        self.add(self.palette(), colours)
        self.add(self.palette("_s"), spec)
        return self.files
