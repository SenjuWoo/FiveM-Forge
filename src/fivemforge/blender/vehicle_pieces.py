"""A picture with a number on every part of a model, for files whose objects have no useful names: --parts "#12=boot" then says what it is."""

import colorsys
from pathlib import Path

import bpy
import numpy as np
from mathutils import Vector
from vehicle_base import NAME, link
from vehicle_read import pieces

WIDTH, HEIGHT = 900, 560
VIEWS = (("front left", (-1, 1.25, 0.5)), ("rear right", (1, -1.25, 0.6)), ("left side", (-1, 0, 0.02)), ("above", (0, -0.02, 1)))
DIGITS = {
    "0": "01110100011000110001100011000101110",
    "1": "00100011000010000100001000010001110",
    "2": "01110100010000100010001000100011111",
    "3": "11111000100010000010000011000101110",
    "4": "00010001100101010010111110001000010",
    "5": "11111100001111000001000011000101110",
    "6": "00110010001000011110100011000101110",
    "7": "11111000010001000100010000100001000",
    "8": "01110100011000101110100011000101110",
    "9": "01110100011000101111000010001001100",
}


def number_colour(n):
    """A colour of its own per number that survives the way through the renderer: five steps per channel."""
    return tuple(x / 4 for x in ((n // 25) % 5, (n // 5) % 5, n % 5))


def linear(c):
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def label(img, x, y, text):
    """White digits on black, three pixels per dot."""
    size = 3
    w, h = (6 * len(text) + 1) * size, 9 * size
    x, y = int(np.clip(x - w // 2, 0, img.shape[1] - w)), int(np.clip(y - h // 2, 0, img.shape[0] - h))
    tile = np.zeros((h, w), bool)
    for i, d in enumerate(text):
        dots = np.array([c == "1" for c in DIGITS[d]]).reshape(7, 5)
        tile[size : 8 * size, (6 * i + 1) * size : (6 * i + 6) * size] = np.kron(dots, np.ones((size, size), bool))
    img[y : y + h, x : x + w, :3] = np.where(tile[::-1, :, None], 1.0, 0.0)


def shot(path):
    bpy.context.scene.render.filepath = str(path)
    bpy.ops.render.render(write_still=True)
    img = bpy.data.images.load(str(path))
    a = np.empty(WIDTH * HEIGHT * 4, np.float32)
    img.pixels.foreach_get(a)
    bpy.data.images.remove(img)
    path.unlink()
    return a.reshape(HEIGHT, WIDTH, 4)


def draw(s, target):
    for o in list(bpy.data.objects):
        bpy.data.objects.remove(o)
    found = pieces(s)
    shown, plain = [], []
    for n, ids in enumerate(found, 1):
        me = bpy.data.meshes.new(f"piece{n}")
        me.from_pydata(s.P[ids].reshape(-1, 3).tolist(), [], np.arange(len(ids) * 3).reshape(-1, 3).tolist())
        for kind, colour in (("id", [linear(c) for c in number_colour(n)]), ("see", colorsys.hsv_to_rgb(n * 0.381 % 1, 0.45, 0.75))):
            m = bpy.data.materials.new(f"{kind}{n}")
            m.diffuse_color = (*colour, 1)
            (shown if kind == "id" else plain).append(m)
        me.materials.append(shown[-1])
        link(me.name, me)
    sc = bpy.context.scene
    sc.render.engine, sc.render.resolution_x, sc.render.resolution_y = "BLENDER_WORKBENCH", WIDTH, HEIGHT
    sc.view_settings.view_transform = "Standard"
    look = sc.display.shading
    look.color_type, look.show_cavity, look.show_backface_culling = "MATERIAL", False, False
    if sc.world is None:
        sc.world = bpy.data.worlds.new("w")
    sc.world.color = (1, 1, 1)
    cam = link("cam", bpy.data.cameras.new("cam"))
    sc.camera, cam.data.type, cam.data.clip_end = cam, "ORTHO", 1000
    lo, hi = s.box()
    size = float((hi - lo).max())
    cam.data.ortho_scale = size * 1.12
    keys = np.array([number_colour(n) for n in range(1, len(found) + 1)])
    ids, pictures = [], []
    path = Path(target).with_suffix(".view.png")
    for _, d in VIEWS:
        d = Vector(d).normalized()
        cam.location = Vector(((lo + hi) / 2).tolist()) + d * size * 2
        cam.rotation_euler = d.to_track_quat("Z", "Y").to_euler()
        look.light, sc.display.render_aa = "FLAT", "OFF"
        for o, m in zip((o for o in sc.objects if o.type == "MESH"), shown):
            o.data.materials[0] = m
        a = shot(path)[..., :3]
        away = np.abs(a[:, :, None] - keys[None, None]).sum(-1)
        ids.append(np.where(away.min(-1) < 0.12, away.argmin(-1) + 1, 0))
        look.light, sc.display.render_aa = "STUDIO", "8"
        for o, m in zip((o for o in sc.objects if o.type == "MESH"), plain):
            o.data.materials[0] = m
        pictures.append(shot(path))
    area = np.array([[(i == n).sum() for i in ids] for n in range(1, len(found) + 1)])
    rows = []
    for n, piece in enumerate(found, 1):
        best = int(area[n - 1].argmax())
        for v, (i, img) in enumerate(zip(ids, pictures)):
            if area[n - 1, v] and (v == best or area[n - 1, v] > 900):
                y, x = np.nonzero(i == n)
                k = (np.abs(x - np.median(x)) + np.abs(y - np.median(y))).argmin()
                label(img, x[k], y[k], str(n))
        a, b = s.box(piece)
        parts, count = np.unique(s.part[piece].astype(str), return_counts=True)
        rows.append(
            {
                "number": n,
                "object": s.objects[int(s.O[piece[0]])][0],
                "is_now": str(parts[count.argmax()]),
                "size_m": [round(float(x), 2) for x in b - a],
                "at": [round(float(x), 2) for x in (a + b) / 2],
                **({} if area[n - 1].any() else {"hidden": True}),
            }
        )
    for img in pictures:
        img[:, -2:, :3] = img[-2:, :, :3] = 0.3
    sheet = np.vstack([np.hstack(pictures[2:]), np.hstack(pictures[:2])]).astype(np.float32)
    sheet[..., 3] = 1
    img = bpy.data.images.new("sheet", sheet.shape[1], sheet.shape[0], is_data=True)
    img.pixels.foreach_set(sheet.ravel())
    img.filepath_raw, img.file_format = str(target), "PNG"
    img.save()
    return {"picture": str(target), "views": [v for v, _ in VIEWS], "name": NAME, "pieces": rows}
