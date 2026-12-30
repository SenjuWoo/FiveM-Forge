"""Pictures of a map or interior from its game files: Sollumz imports the drawables, this places them and finds the cameras.

args: folder with *.ydr.xml, textures (folder with *.dds), models {name: null | [lo, hi] | {points, faces, colour}} (null = in the folder, a box = drawn as a box),
entities [[name, [x, y, z], [x, y, z, w], [scale xy, scale z]]], rooms [[name, lo, hi]], levels [[name, floor, cut]] (from above, with everything over the cut
taken away), swing {number of an entity: rotation} (doors as they stand in the cameras with "open"), frame [lo, hi] (what the levels show), around (bool: three more views per room), outside (bool), out, width, height
"""
import math
from pathlib import Path

import bpy
import numpy
from forge_bl import args, done
from mathutils import Matrix, Quaternion, Vector

FOLDER, OUT = Path(args["folder"]), Path(args["out"])
scene = bpy.context.scene
for o in list(bpy.data.objects):
    bpy.data.objects.remove(o)

# ---- models
files = [p.name for n, box in args["models"].items() if box is None for p in (FOLDER / f"{n}.ydr.xml", FOLDER / f"{n}.yft.xml") if p.is_file()]
if files:
    bpy.ops.sollumz.import_assets(directory=str(FOLDER), files=[{"name": f} for f in files], use_custom_settings=True)
textures = {p.stem.lower(): p for p in Path(args["textures"]).rglob("*.dds")}
missing = set()
for mat in bpy.data.materials:
    for node in mat.node_tree.nodes if mat.node_tree else ():
        if node.type != "TEX_IMAGE":
            continue
        name = (getattr(node, "sollumz_texture_name", "") or (node.image.name if node.image else "")).lower()
        if name in textures:
            node.image = bpy.data.images.load(str(textures[name]), check_existing=True)
            if "bump" in node.name.lower() or "spec" in node.name.lower():
                node.image.colorspace_settings.name = "Non-Color"
        elif name:
            missing.add(name)
            node.image = None
        elif node.image and not node.image.has_data:
            node.image = None
    # a texture that is not here: concrete grey, a flat normal, opaque. An empty image node is black, also behind the mixers of terrain
    for link in list(mat.node_tree.links) if mat.node_tree else ():
        node, sock = link.from_node, link.to_socket
        if node.type != "TEX_IMAGE" or node.image is not None:
            continue
        plate = "bump" in node.name.lower() or "normal" in node.name.lower()
        value = 0.0 if link.from_socket.name == "Alpha" else 0.5  # a decal without its picture is better not there
        mat.node_tree.links.remove(link)
        if not hasattr(sock, "default_value"):
            continue
        if sock.type == "RGBA":
            sock.default_value = (0.5, 0.5, 1.0, 1.0) if plate else (0.58, 0.59, 0.60, 1.0)
        elif sock.type == "VECTOR":
            sock.default_value = (0.5, 0.5, 1.0) if plate else (0.58, 0.59, 0.60)
        elif sock.type == "VALUE":
            sock.default_value = value



def shader(mat) -> str:
    return (getattr(getattr(mat, "shader_properties", None), "filename", "") or "").lower()


for root in [o for o in bpy.data.objects if o.parent is None]:  # the bodies inside a tree that only throw its shadow
    mats = {m for o in (root, *root.children_recursive) if o.type == "MESH" for m in o.data.materials if m and m.node_tree}
    leaves = any(shader(m).startswith("trees_") for m in mats)
    for mat in mats:
        out = next((n for n in mat.node_tree.nodes if n.type == "OUTPUT_MATERIAL"), None)
        if out and ("shadow_proxy" in shader(mat) or leaves and shader(mat) == "cpv_only.sps"):
            mat.node_tree.links.new(mat.node_tree.nodes.new("ShaderNodeBsdfTransparent").outputs[0], out.inputs["Surface"])

sources = {}
for name, box in args["models"].items():
    if box is None:
        root = bpy.data.objects.get(name)
        if root is None:
            continue
        family = [root, *root.children_recursive]
        parts = []
        for o in family:
            if o.type == "MESH" and "collision" not in str(getattr(o, "sollum_type", "")) and "bound" not in str(getattr(o, "sollum_type",
                                                                                                                         "")) or o.type == "LIGHT":
                m = Matrix.Identity(4)
                p = o
                while p is not None and p is not root:
                    m = p.matrix_parent_inverse @ p.matrix_basis @ m
                    p = p.parent
                parts.append((o.data, m))
        sources[name] = parts
        for o in family:
            bpy.data.objects.remove(o)
    elif isinstance(box, dict) and "frame" in box:  # only its edges, so it hides nothing
        a, b = box["frame"]
        t = max(0.05, max(b[i] - a[i] for i in range(3)) * 0.002)
        verts, faces = [], []
        for axis in range(3):
            i, j = [k for k in range(3) if k != axis]
            for u in (a[i], b[i]):
                for v in (a[j], b[j]):
                    n = len(verts)
                    for du, dv, w in ((-t, -t, a[axis]), (t, -t, a[axis]), (t, t, a[axis]), (-t, t, a[axis]), (-t, -t, b[axis]), (t, -t, b[axis]),
                                      (t, t, b[axis]), (-t, t, b[axis])):
                        p = [0.0, 0.0, 0.0]
                        p[i], p[j], p[axis] = u + du, v + dv, w
                        verts.append(p)
                    faces += [[n + k for k in f] for f in ((0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7), (0, 1, 2, 3), (4, 5, 6, 7))]
        mesh = bpy.data.meshes.new(name)
        mesh.from_pydata(verts, [], faces)
        sources[name] = [(mesh, Matrix.Identity(4))]
    elif isinstance(box, dict):
        mesh = bpy.data.meshes.new(name)
        mesh.from_pydata(box["points"], [], box["faces"])
        sources[name] = [(mesh, Matrix.Identity(4))]
    else:
        lo, hi = map(Vector, box)
        mesh = bpy.data.meshes.new(name)
        c = [(x, y, z) for x in (lo.x, hi.x) for y in (lo.y, hi.y) for z in (lo.z, hi.z)]
        mesh.from_pydata(c, [], [(0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3)])
        sources[name] = [(mesh, Matrix.Identity(4))]
grey = bpy.data.materials.new("stand-in")
grey.diffuse_color = (0.35, 0.45, 0.6, 1)
grey.use_nodes = True
grey.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = (0.25, 0.35, 0.5, 1)
plain = grey.copy()
plain.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = (0.6, 0.58, 0.54, 1)
framed = grey.copy()
framed.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = (0.75, 0.05, 0.5, 1)


def painted(colour):
    """A mark: its colour whatever the light is."""
    mat = bpy.data.materials.new("mark")
    mat.use_nodes = True
    glow = mat.node_tree.nodes.new("ShaderNodeEmission")
    glow.inputs["Color"].default_value = (*colour, 1)
    mat.node_tree.links.new(glow.outputs[0], next(n for n in mat.node_tree.nodes if n.type == "OUTPUT_MATERIAL").inputs["Surface"])
    return mat


points, lights = [], 0
swings = []  # (mesh, its place with the door shut, and open)
of_entity: dict[int, list] = {}  # number in args["entities"]: its meshes
for number, (name, pos, (x, y, z, w), *more) in enumerate(args["entities"]):
    flat, up = more[0] if more else (1, 1)
    at = Matrix.Translation(pos) @ Quaternion((w, x, y, z)).to_matrix().to_4x4() @ Matrix.Diagonal((flat, flat, up, 1))
    for data, m in sources.get(name, ()):
        o = bpy.data.objects.new(name, data)
        o.matrix_world = at @ m
        scene.collection.objects.link(o)
        if o.type == "MESH":
            of_entity.setdefault(number, []).append(o)
            if str(number) in args.get("swing", {}):
                x, y, z, w = args["swing"][str(number)]
                swings.append((o, o.matrix_world.copy(), Matrix.Translation(pos) @ Quaternion((w, x, y, z)).to_matrix().to_4x4() @ m))
            box = args["models"][name]
            if box is not None and not data.materials:
                data.materials.append(grey if isinstance(box, list) else framed if "frame" in box else painted(box["colour"]) if "colour" in box else plain)
            points += [o.matrix_world @ Vector(c) for c in o.bound_box]
        else:
            lights += 1
bpy.context.view_layer.update()

# ---- light and camera
world = scene.world or bpy.data.worlds.new("sky")
scene.world = world
world.use_nodes = True
sky = world.node_tree.nodes.get("Background") or world.node_tree.nodes.new("ShaderNodeBackground")
sky.inputs[0].default_value = (0.55, 0.68, 0.85, 1)
sun = bpy.data.objects.new("sun", bpy.data.lights.new("sun", "SUN"))
sun.data.energy, sun.data.angle = 3.0, 0.02
sun.rotation_euler = (math.radians(48), 0, math.radians(35))
scene.collection.objects.link(sun)
camera = bpy.data.objects.new("camera", bpy.data.cameras.new("camera"))
scene.collection.objects.link(camera)
scene.camera = camera
camera.data.clip_start, camera.data.clip_end = 0.02, 5000
engines = [e.identifier for e in type(scene.render).bl_rna.properties["engine"].enum_items]
scene.render.engine = next((e for e in ("BLENDER_EEVEE", "BLENDER_EEVEE_NEXT") if e in engines), "CYCLES")
if hasattr(scene.eevee, "use_raytracing"):
    scene.eevee.use_raytracing = True
scene.eevee.taa_render_samples = 32
scene.render.resolution_x, scene.render.resolution_y = args["width"], args["height"]
scene.view_settings.view_transform = "Standard" if args.get("flat") else "AgX"
graph = bpy.context.evaluated_depsgraph_get()


blank: list[str] = []  # pictures of one colour: the camera is in something or looks at nothing


def shoot(name, eye, target, fov, sky_light, exposure, ortho=None, annotate_labels=None):
    camera.location = eye
    camera.rotation_euler = (Vector(target) - Vector(eye)).to_track_quat("-Z", "Y").to_euler()
    if ortho:
        camera.data.type = "ORTHO"
        camera.data.ortho_scale = float(ortho)
    else:
        camera.data.type = "PERSP"
        camera.data.angle = math.radians(fov)
    sky.inputs[1].default_value = sky_light
    scene.view_settings.exposure = exposure
    path = OUT / f"{name}.png"
    if name in args.get("have", ()):   # taken before Blender died
        return str(path)
    scene.render.filepath = str(path)
    bpy.ops.render.render(write_still=True)
    shot = bpy.data.images.load(str(path))
    pixels = numpy.empty(len(shot.pixels), dtype=numpy.float32)
    shot.pixels.foreach_get(pixels)
    bpy.data.images.remove(shot)
    if pixels.reshape(-1, 4)[:, :3].std(axis=0).max() < 0.01:
        blank.append(name)
    if annotate_labels:
        _stamp_labels(path, eye, annotate_labels)
    return str(path)


_FONT = bytes.fromhex(
    "000000000000005f00000007000700147f147f14242a7f2a12231308646236495522500005030000001c2241000041221c0014083e081408083e080800503000000808080808"
    "006060000020100804023e5149453e00427f400042615149462141454b311814127f1027454545393c4a49493001710905033649494936064949291e00363600000056360000"
    "0814224100141414141400412214080201510906324979413e7e1111117e7f494949363e414141227f4141221c7f494949417f090909013e4149497a7f0808087f00417f4100"
    "2040413f017f081422417f404040407f020c027f7f0408107f3e4141413e7f090909063e4151215e7f09192946464949493101017f01013f4040403f1f2040201f3f4038403f"
    "631408146307087008076151494543007f41410002040810200041417f0004020102044040404040000102040020545454787f484444383844444420384444487f3854545418"
    "087e0901020c5252523e7f0804047800447d40002040443d007f1028440000417f40007c041804787c0804047838444444387c14141408081414187c7c080404084854545420"
    "043f4440203c4040207c1c2040201c3c4030403c44281028440c5050503c4464544c44")


def _stamp_labels(path, eye, labels):
    """Project visible entity ids onto the rendered PNG using numpy + 5x7 bitmap font (no Pillow needed)."""
    import numpy as np
    from bpy_extras.object_utils import world_to_camera_view

    bpy.context.view_layer.update()
    eye_v = Vector(eye)
    W, H = int(args["width"]), int(args["height"])
    img = bpy.data.images.load(str(path), check_existing=False)
    px = np.array(img.pixels[:], dtype=np.float32).reshape(H, W, 4)
    scale = 2 if W >= 800 else 1
    placed = []
    # Draw nearest visible labels first, cap at 35 to keep the render readable
    candidates = []
    for item in labels:
        own = of_entity.get(item["entity"])
        if not own:
            continue
        lo, hi = extent(own)
        pt = (lo + hi) / 2
        dist = (pt - eye_v).length
        if dist < 0.4 or dist > 26.0:
            continue
        ndc = world_to_camera_view(scene, camera, pt)
        if not (0.04 <= ndc.x <= 0.96 and 0.04 <= ndc.y <= 0.96 and ndc.z > 0.2):
            continue
        if not sees(eye_v, pt, own):
            continue
        candidates.append((dist, str(item["id"]), int(ndc.x * W), int(ndc.y * H)))
    candidates.sort(key=lambda r: r[0])
    for _, text, cx, cy in candidates[:35]:
        tw = len(text) * 6 * scale + 4 * scale
        th = 7 * scale + 4 * scale
        x0 = max(2, min(W - tw - 2, cx - tw // 2))
        y0 = max(2, min(H - th - 2, cy - th // 2))
        if any(not (x0 + tw < ox0 or x0 > ox1 or y0 + th < oy0 or y0 > oy1) for ox0, oy0, ox1, oy1 in placed):
            continue
        placed.append((x0, y0, x0 + tw, y0 + th))
        # Note: Blender image pixel buffer row 0 is at the BOTTOM
        px[y0:y0 + th, x0:x0 + tw, :3] = (0.06, 0.08, 0.14)
        px[y0:y0 + th, x0:x0 + tw, 3] = 1.0
        tx, ty = x0 + 2 * scale, y0 + 2 * scale
        for i, ch in enumerate(text):
            k = (ord(ch) - 32) * 5
            glyph = _FONT[k:k + 5] if 0 <= k < len(_FONT) else b"\x7f\x41\x41\x41\x7f"
            for col, bits in enumerate(glyph):
                for row in range(7):
                    if bits >> row & 1:
                        # flip row so top bit of glyph is higher Y in bottom-up image
                        gy = ty + (6 - row) * scale
                        gx = tx + (i * 6 + col) * scale
                        px[gy:gy + scale, gx:gx + scale, :3] = (1.0, 0.96, 0.72)
    img.pixels[:] = px.ravel().tolist()
    img.filepath_raw = str(path)
    img.file_format = "PNG"
    img.save()
    bpy.data.images.remove(img)


def reach(origin, way, far=60.0):
    hit, place, normal, _, _, _ = scene.ray_cast(graph, origin, way, distance=far)
    return ((place - origin).length, normal) if hit else (far, None)


def extent(objects):
    pts = [o.matrix_world @ Vector(c) for o in objects for c in o.bound_box]
    return Vector(min(p[i] for p in pts) for i in range(3)), Vector(max(p[i] for p in pts) for i in range(3))


def sees(eye, point, own):
    """Is the first thing on the way to this point one of these objects, or nothing at all?"""
    way = point - eye
    hit, place, _, _, thing, _ = scene.ray_cast(graph, eye, way.normalized(), distance=way.length + 0.1)
    return not hit or thing.name in {o.name for o in own} or (place - eye).length > way.length - 0.05


def best_side(own, room, fov):
    """(eye, target, how much of the object it sees) of the best of 48 places around it, inside its room when it has one."""
    lo, hi = extent(own)
    mid, half = (lo + hi) / 2, (hi - lo) / 2
    if room and not all(room[0][i] - 0.5 <= mid[i] <= room[1][i] + 0.5 for i in range(3)):
        room = None  # some authors leave a box that does not fit the room
    away = max(half.length / math.sin(math.radians(fov) * args["height"] / args["width"] / 2) * 1.1, 0.8)
    marks = [mid, *(mid + Vector((half.x * a, half.y * b, half.z * c)) * 0.8 for a in (-1, 1) for b in (-1, 1) for c in (-1, 1))]
    best = None
    for far in (1.0, 0.7, 0.5):
        for rise in (22, 40):
            for k in range(12):
                turn, up = math.radians(30 * k - 120), math.radians(rise)
                eye = mid + Vector((math.cos(turn) * math.cos(up), math.sin(turn) * math.cos(up), math.sin(up))) * away * far
                if room and not all(room[0][i] - 0.05 <= eye[i] <= room[1][i] + 0.05 for i in range(3)):
                    continue
                if reach(eye, Vector((0, 0, -1)), 0.15)[1] is not None:
                    continue
                score = sum(sees(eye, m, own) for m in marks) / len(marks) + 0.1 * far
                if best is None or score > best[2] + 1e-6:
                    best = (eye, mid, score)
    return best


def border(p, way, lo, hi):
    """Metres to the edge of the room's box."""
    return min((((hi[a] if way[a] > 0 else lo[a]) - p[a]) / way[a] for a in (0, 1) if abs(way[a]) > 1e-6), default=14)


def best_corner(lo, hi):
    """Where in a room a person sees most of it: standing on its floor, looking along the longest open directions."""
    best = None
    z = lo[2] + 1.65
    for i in range(7):
        for j in range(7):
            p = Vector((lo[0] + (hi[0] - lo[0]) * (i + 0.5) / 7, lo[1] + (hi[1] - lo[1]) * (j + 0.5) / 7, z))
            down, floor = reach(p, Vector((0, 0, -1)), 2.5)
            if floor is None or floor.z < 0.7 or not 0.9 < down < 1.9:
                continue
            _, ceiling = reach(p, Vector((0, 0, 1)), hi[2] - lo[2])
            if ceiling is None or ceiling.z > -0.3:
                continue  # beside the room, on the roof of the one below
            seen = []
            for k in range(36):
                way = Vector((math.cos(math.radians(10 * k)), math.sin(math.radians(10 * k)), 0))
                seen.append(min(reach(p, way)[0], border(p, way, lo, hi) + 0.5))
            if min(seen) < 0.35:
                continue
            for k in range(36):
                view = [seen[(k + d) % 36] for d in (-4, -3, -2, -1, 0, 1, 2, 3, 4)]
                score = sum(math.sqrt(v) for v in view) - (3 if view[4] < 1.5 else 0)
                if best is None or score > best[0]:
                    best = (score, p, math.radians(10 * k))
    return best


made, blind, hidden = [], [], []
annotate_labels = args["labels"] if args.get("annotate") and args.get("labels") else None
for cam_spec in args.get("cameras") or ():
    for thing, shut, wide in swings:
        thing.matrix_world = wide if cam_spec.get("open") else shut
    if swings:
        bpy.context.view_layer.update()
        graph = bpy.context.evaluated_depsgraph_get()
    if "eyes" in cam_spec:  # the first place that sees it
        cam_spec["eye"] = next((e for e in cam_spec["eyes"] if sees(Vector(e), Vector(cam_spec["target"]), ())), cam_spec["eyes"][-1])
    if "object" in cam_spec:
        own = of_entity.get(cam_spec["object"])
        spot = best_side(own, cam_spec.get("room"), cam_spec["fov"]) if own else None
        if spot is None or spot[2] < 0.3:
            hidden.append(cam_spec["name"])
        if spot is None:
            continue
        cam_spec["eye"], cam_spec["target"] = spot[:2]
    elif cam_spec.get("free"):
        start, way = Vector(cam_spec["target"]), Vector(cam_spec["eye"]) - Vector(cam_spec["target"])
        clear = 0.35 + reach(start + way.normalized() * 0.35, way.normalized(), way.length)[0] - 0.15
        cam_spec["eye"] = start + way.normalized() * max(0.7, min(way.length, clear))
    made.append({
        "view": cam_spec["name"],
        "file": shoot(cam_spec["name"], cam_spec["eye"], cam_spec["target"], cam_spec.get("fov", 75),
                      cam_spec.get("sky", 0.75), cam_spec.get("exposure", 0.25),
                      ortho=cam_spec.get("ortho"), annotate_labels=annotate_labels if not cam_spec.get("ortho") else None),
    })
for name, lo, hi in args["rooms"]:
    spot = best_corner(lo, hi)
    if spot is None:
        blind.append(name)
        continue
    _, eye, angle = spot
    for k in range(4 if args["around"] else 1):
        view = name + (f"_{90 * k}" if k else "")
        way = Vector((math.cos(angle + k * math.pi / 2), math.sin(angle + k * math.pi / 2), 0))
        at = eye
        if reach(eye, way)[0] < 3:  # close before a wall: a step back
            at = eye - way * max(0, min(reach(eye, -way)[0], border(eye, -way, lo, hi)) - 0.3)
        made.append({"view": view, "file": shoot(view, at, at + way + Vector((0, 0, -0.16)), 82, 0.35, 0.6, annotate_labels=annotate_labels)})
if points:
    lo = Vector(min(p[i] for p in points) for i in range(3))
    hi = Vector(max(p[i] for p in points) for i in range(3))
    mid = (lo + hi) / 2
for name, floor, cut in args["levels"] if points else ():
    a, b = map(Vector, args["frame"])
    wide, high = args["width"], args["height"]  # the scale is what the longer side of the picture shows
    scale = max((b.x - a.x) / wide, (b.y - a.y) / high) * max(wide, high) * 1.04
    middle = (a + b) / 2
    camera.data.clip_start, camera.data.clip_end = hi.z + 10 - cut, hi.z + 10 - floor + 1
    made.append({"view": name, "file": shoot(name, (middle.x, middle.y, hi.z + 10), (middle.x, middle.y + 0.0001, floor), 50, 1.0, 0.8, ortho=scale)})
    camera.data.type, camera.data.clip_start, camera.data.clip_end = "PERSP", 0.02, 5000
if args["outside"] and points:
    corners = [Vector((x, y, z)) - mid for x in (lo.x, hi.x) for y in (lo.y, hi.y) for z in (lo.z, hi.z)]
    wide = math.tan(math.radians(25))
    high = wide * args["height"] / args["width"]
    for name, way in (("outside_south_west", (-0.75, -1, 0.42)), ("outside_north_east", (0.75, 1, 0.42)), ("top", (0, -0.001, 1))):
        way = Vector(way).normalized()
        right = Vector((0, 0, 1)).cross(way).normalized()
        up = way.cross(right)
        back = max(c.dot(way) + max(abs(c.dot(right)) / wide, abs(c.dot(up)) / high) for c in corners)
        made.append({"view": name, "file": shoot(name, mid + way * back * 1.06, mid, 50, 0.8, 0)})
done({"pictures": made, "lights": lights, **({"hidden": hidden} if hidden else {}), **({"no_standing_room": blind} if blind else {}), **({"blank": blank} if blank else {}),
      **({"missing_textures": sorted(missing)[:20]} if missing else {})})
