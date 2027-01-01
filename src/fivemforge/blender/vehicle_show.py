"""A finished vehicle as close to the game as a picture outside of it gets: the shared pictures of the game, the shade in the vertex colours, the
black and the clear places of the glass, the paint of the player, and lamps that burn when their number says so.

args: folder and name as in vehicle_scene.py, picture, pictures {texture: file}, paint and paint2 [red, green, blue], size [width, height]
Nine pictures: front, rear, side; head lamp, tail lamp, window; front and rear with the lamps on, and from above. In the two by night a dot stands where the game draws the glow of a lamp: at its bone.
Not in it: normal maps and the light of the game.
"""

import re
from pathlib import Path

import bpy
import numpy as np
from forge_bl import args, done
from mathutils import Vector
from vehicle_scene import drawn, level, load, wheels

WIDTH, HEIGHT = args.get("size") or (760, 460)
LAYERS = {"PRIMARY": "paint", "SECONDARY": "paint2"}
SCENE = bpy.context.scene


def picture(node):
    """The picture of a sampler: one the vehicle brings, or one all vehicles share."""
    name = Path(node.image.name).stem.lower() if node and node.image else ""
    name = re.sub(r"\.dds$", "", name)
    file = args["pictures"].get(name)
    return bpy.data.images.load(file, check_existing=True) if file else None


class Surface:
    """New nodes for one material, out of what its shader does with pictures and vertex colours."""

    def __init__(self, m, lamps):
        self.shader = m.shader_properties.filename.lower().split(".")[0]
        names = {n.name: n for n in m.node_tree.nodes if n.type == "TEX_IMAGE"}
        self.image = picture(names.get("DiffuseSampler") or names.get("PlateBgSampler"))
        layer = m.sz_paint_layer if re.search("paint|tire|shuts", self.shader) else ""
        self.tint = args[LAYERS[layer]] if layer in LAYERS else (0.55, 0.56, 0.58) if layer == "WHEEL" else None
        m.use_backface_culling = True
        self.tree, self.lamps = m.node_tree, lamps
        self.tree.nodes.clear()
        self.out = self.node("ShaderNodeOutputMaterial")
        shade = self.node("ShaderNodeVertexColor", layer_name="Color 1")
        red = self.node("ShaderNodeSeparateColor", shade.outputs["Color"]).outputs[0]
        self.shade = self.node("ShaderNodeMath", red, 1 / 2.2, operation="POWER").outputs[0]  # the numbers of the file, not their colour
        self.number = shade.outputs["Alpha"]
        colour = self.colour()
        see_through = re.search("glass|badge|decal|lights|dash", self.shader) is not None
        m.surface_render_method = "BLENDED" if see_through else "DITHERED"
        self.finish(self.dirty(colour, names.get("DirtSampler")), see_through)
        if "mesh" in self.shader or "badge" in self.shader or "tire" in self.shader:
            self.mirror(picture(names.get("SpecSampler")))

    def dirty(self, colour, sampler):
        """Some mud as on a car that was driven: on a map that repeats it, stripes all over the paint. Which map it lies on is up to the shader."""
        mud = picture(sampler) if any(x in self.shader for x in ("mesh", "paint", "tire")) else None
        if not mud:
            return colour
        own = {"vehicle_mesh": 1, "vehicle_tire": 1, "vehicle_paint1": 1, "vehicle_paint8": 2, "vehicle_paint9": 2}.get(self.shader, 0)
        at = self.node("ShaderNodeUVMap", uv_map=f"UVMap {own}").outputs[0]
        green = self.node("ShaderNodeSeparateColor", self.node("ShaderNodeTexImage", at, image=mud).outputs["Color"]).outputs[1]
        mix = self.node("ShaderNodeMix", data_type="RGBA")
        self.tree.links.new(self.node("ShaderNodeMath", green, 0.35, operation="MULTIPLY").outputs[0], mix.inputs["Factor"])
        for socket, v in zip([x for x in mix.inputs if x.type == "RGBA"], (colour, (0.231, 0.224, 0.204, 1))):
            if isinstance(v, bpy.types.NodeSocket):
                self.tree.links.new(v, socket)
            else:
                socket.default_value = v
        return next(x for x in mix.outputs if x.type == "RGBA")

    def mirror(self, image):
        """Chrome is black with a strong mirror in the game: without it the picture would show a black hole there."""
        if not image:
            return
        body = next(n for n in self.tree.nodes if n.type == "BSDF_PRINCIPLED")
        place = self.node("ShaderNodeUVMap", uv_map="UVMap 0").outputs[0]
        image.colorspace_settings.name = "Non-Color"
        strength, sharp, fresnel = self.node("ShaderNodeSeparateColor", self.node("ShaderNodeTexImage", place, image=image).outputs["Color"]).outputs
        glance = self.node("ShaderNodeMath", strength, fresnel, operation="MULTIPLY").outputs[0]
        mirror = self.node("ShaderNodeBsdfPrincipled")
        mirror.inputs["Base Color"].default_value, mirror.inputs["Metallic"].default_value = (0.9, 0.9, 0.9, 1), 1
        self.tree.links.new(self.node("ShaderNodeMath", 1.0, sharp, operation="SUBTRACT").outputs[0], mirror.inputs["Roughness"])
        link = next(x for x in self.tree.links if x.from_node == body)
        to = link.to_socket
        self.tree.links.new(self.node("ShaderNodeMixShader", glance, body.outputs[0], mirror.outputs[0]).outputs[0], to)

    def node(self, kind, *values, **settings):
        n = self.tree.nodes.new(kind)
        for k, v in settings.items():
            setattr(n, k, v)
        for socket, v in zip(n.inputs, values):
            if isinstance(v, bpy.types.NodeSocket):
                self.tree.links.new(v, socket)
            else:
                socket.default_value = v
        return n

    def times(self, a, b):
        n = self.node("ShaderNodeVectorMath", operation="MULTIPLY")
        for socket, v in zip(n.inputs, (a, b)):
            if isinstance(v, bpy.types.NodeSocket):
                self.tree.links.new(v, socket)
            else:
                socket.default_value = v[:3]
        return n.outputs[0]

    def colour(self):
        self.alpha = 1.0
        if self.image:
            place = self.node("ShaderNodeUVMap", uv_map="UVMap 0")
            n = self.node("ShaderNodeTexImage", place.outputs[0], image=self.image)
            c, self.alpha = n.outputs["Color"], n.outputs["Alpha"]
        else:
            c = (0.5, 0.5, 0.5) if "paint" in self.shader else (0.9, 0.1, 0.9)  # loud: this picture is in no dictionary
        if self.tint:
            c = self.times(c, self.tint)
        dim = self.node("ShaderNodeCombineXYZ", self.shade, self.shade, self.shade).outputs[0]
        return self.times(c, dim)

    def finish(self, colour, see_through):
        paint, glass = "paint" in self.shader, "vehglass" in self.shader
        body = self.node("ShaderNodeBsdfPrincipled")
        self.tree.links.new(colour, body.inputs["Base Color"])
        body.inputs["Roughness"].default_value = 0.05 if glass else 0.3 if paint else 0.45 if "lights" in self.shader else 0.6
        body.inputs["Metallic"].default_value = 0.35 if paint else 0
        body.inputs["Coat Weight"].default_value, body.inputs["Coat Roughness"].default_value = float(paint), 0.03
        surface = body.outputs[0]
        if "lightsemissive" in self.shader:
            always = self.node("ShaderNodeMath", self.number, 0.002, operation="LESS_THAN").outputs[0]
            on = self.node("ShaderNodeMath", always, float(self.lamps), operation="MAXIMUM").outputs[0]
            self.tree.links.new(colour, body.inputs["Emission Color"])
            self.tree.links.new(self.node("ShaderNodeMath", on, 6.0, operation="MULTIPLY").outputs[0], body.inputs["Emission Strength"])
        if see_through and isinstance(self.alpha, bpy.types.NodeSocket):
            clear = self.node("ShaderNodeBsdfTransparent").outputs[0]
            surface = self.node("ShaderNodeMixShader", self.alpha, clear, surface).outputs[0]
        self.tree.links.new(surface, self.out.inputs[0])


def dress(lamps):
    for m in [m for m in bpy.data.materials if m.node_tree and m.sollum_type == "sollumz_material_shader"]:
        other = m.copy()
        other["of"] = m.name
        Surface(other, lamps)
        yield m, other


def wear(objects, clothes):
    """Put the day or the night version of every material on."""
    for me in {o.data for o in objects}:
        for i, m in enumerate(me.materials):
            if m:
                me.materials[i] = clothes[m.get("of") or m.name]


def studio():
    """A bright sky over a dark ground, so that paint and glass have something to mirror, and a sun."""
    world = bpy.data.worlds.new("sky")
    SCENE.world = world
    world.use_nodes = True
    t = world.node_tree
    place, split, ramp = t.nodes.new("ShaderNodeTexCoord"), t.nodes.new("ShaderNodeSeparateXYZ"), t.nodes.new("ShaderNodeValToRGB")
    t.links.new(place.outputs["Generated"], split.inputs[0])
    half = t.nodes.new("ShaderNodeMath")
    half.operation, half.inputs[1].default_value, half.inputs[2].default_value = "MULTIPLY_ADD", 0.5, 0.5
    t.links.new(split.outputs[2], half.inputs[0])
    t.links.new(half.outputs[0], ramp.inputs[0])
    e = ramp.color_ramp.elements
    e[0].position, e[0].color = 0.49, (0.10, 0.10, 0.10, 1)
    e[1].position, e[1].color = 0.53, (0.75, 0.80, 0.88, 1)
    top = ramp.color_ramp.elements.new(1)
    top.color = (0.20, 0.35, 0.65, 1)
    t.links.new(ramp.outputs[0], next(n for n in t.nodes if n.type == "BACKGROUND").inputs[0])
    sun = bpy.data.objects.new("sun", bpy.data.lights.new("sun", "SUN"))
    sun.data.energy, sun.rotation_euler = 2.5, (0.7, 0.25, 0.5)
    SCENE.collection.objects.link(sun)
    return world, sun


def dot(at, colour):
    bpy.ops.mesh.primitive_uv_sphere_add(radius=0.02, location=at)
    o, m = bpy.context.object, bpy.data.materials.new("glow")
    m.use_nodes = True
    body = next(x for x in m.node_tree.nodes if x.type == "BSDF_PRINCIPLED")
    body.inputs["Emission Color"].default_value, body.inputs["Emission Strength"].default_value = colour, 4
    o.data.materials.append(m)
    return o


class Eye:
    def __init__(self, low, high):
        self.middle, self.size = (low + high) / 2, (high - low).length
        self.cam = bpy.data.objects.new("cam", bpy.data.cameras.new("cam"))
        SCENE.collection.objects.link(self.cam)
        SCENE.camera = self.cam
        engines = [e.identifier for e in bpy.types.RenderSettings.bl_rna.properties["engine"].enum_items]
        SCENE.render.engine = "BLENDER_EEVEE_NEXT" if "BLENDER_EEVEE_NEXT" in engines else "BLENDER_EEVEE"
        SCENE.eevee.taa_render_samples = 24
        SCENE.view_settings.view_transform = "Standard"
        SCENE.render.resolution_x, SCENE.render.resolution_y = WIDTH, HEIGHT
        self.shots = []

    def shot(self, way, at=None, width=None, glow=()):
        """`width` metres of the thing at `at` fill the picture. glow: (place, colour) of lamps; the game draws it over what stands in front."""
        d = Vector(way).normalized()
        at, width = at or self.middle, width or self.size * 0.92
        self.cam.data.lens = 60
        self.cam.data.clip_start, self.cam.data.clip_end = 0.02, 500
        self.cam.location = at + d * width * 60 / 36
        self.cam.rotation_euler = d.to_track_quat("Z", "Y").to_euler()
        dots = [dot(p + (self.cam.location - p).normalized() * 0.6, colour) for p, colour in glow]
        path = Path(args["picture"]).with_suffix(f".{len(self.shots)}.png")
        SCENE.render.filepath = str(path)
        bpy.ops.render.render(write_still=True)
        for o in dots:
            bpy.data.objects.remove(o)
        img = bpy.data.images.load(str(path))
        a = np.empty(WIDTH * HEIGHT * 4, np.float32)
        img.pixels.foreach_get(a)
        path.unlink()
        a = a.reshape(HEIGHT, WIDTH, 4)
        a[:, -2:, :3] = a[-2:, :, :3] = 0.2
        self.shots.append(a)


def main():
    root = load()
    objects = drawn(root)
    objects += wheels(root)
    for o in bpy.data.objects:
        o.hide_set(False)
        o.hide_render = o not in objects
    fine = "very_high" if any(o.sz_lods.very_high.mesh for o in objects) else "high"
    objects = level(objects, fine)
    bpy.context.view_layer.update()
    points = np.array([(o.matrix_world @ Vector(c))[:] for o in objects for c in o.bound_box])
    low, high = Vector(points.min(0)), Vector(points.max(0))
    bones = {b.name.lower(): root.matrix_world @ b.head_local for b in root.data.bones}
    day, night = ({m.name: other for m, other in dress(on)} for on in (False, True))
    world, sun = studio()
    eye = Eye(low, high)
    wide = high.x - low.x

    def near(names, otherwise):
        return next((bones[n] for n in names if n in bones), Vector(otherwise))

    head = near(("headlight_l",), (low.x * 0.7, high.y, eye.middle.z))
    tail = near(("taillight_l",), (low.x * 0.7, low.y, eye.middle.z))
    door = near(("window_lf", "door_dside_f"), (low.x, 0, high.z - 0.3))
    wear(objects, day)
    eye.shot((-1, 1.25, 0.45))
    eye.shot((1, -1.2, 0.5))
    eye.shot((-1, 0, 0.08))
    eye.shot((-0.55, 1, 0.18), head, 0.75 * wide)
    eye.shot((-0.45, -1, 0.22), tail, 0.75 * wide)
    eye.shot((-1, 0.75, 0.35), door, 0.95 * wide)
    wear(objects, night)
    sun.data.energy = 0.05
    next(n for n in world.node_tree.nodes if n.type == "BACKGROUND").inputs[1].default_value = 0.12
    eye.shot((-0.7, 1.3, 0.3), glow=[(bones[n], (1, 0.85, 0.5, 1)) for n in ("headlight_l", "headlight_r") if n in bones])
    eye.shot((0.7, -1.3, 0.35), glow=[(bones[n], (1, 0.02, 0.02, 1)) for n in ("taillight_l", "taillight_r") if n in bones])
    wear(objects, day)
    sun.data.energy = 2.5
    next(n for n in world.node_tree.nodes if n.type == "BACKGROUND").inputs[1].default_value = 1
    eye.shot((-0.35, -0.5, 1.2))
    sheet = np.vstack([np.hstack(eye.shots[i : i + 3]) for i in (6, 3, 0)])  # Blender counts rows from below
    sheet[..., 3] = 1
    img = bpy.data.images.new("sheet", sheet.shape[1], sheet.shape[0], is_data=True)
    img.pixels.foreach_set(sheet.astype(np.float32).ravel())
    img.filepath_raw, img.file_format = args["picture"], "PNG"
    img.save()
    wanted = {re.sub(r"\.dds$", "", Path(n.image.name).stem.lower()) for m in bpy.data.materials if m.node_tree and m.sollum_type == "sollumz_material_shader"
              for n in m.node_tree.nodes if n.type == "TEX_IMAGE" and n.image and n.name in ("DiffuseSampler", "PlateBgSampler")}
    done({"picture": args["picture"], "level": fine, "without_picture": sorted(wanted - set(args["pictures"]))})


main()
