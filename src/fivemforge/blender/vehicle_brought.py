"""A model somebody brings along for a car that is open already: a spoiler, a light bar, a wheel. It gets the materials and levels of a vehicle part.

b = Brought("ducktail.glb", "viper_spoiler_1", car, "boot")
b.fit(low, high, at=None)          # where it goes, when it was not modelled on this car; -> a sentence about what was done
b.meshes()                         # {"very_high": mesh, ...} in the space of the car
b.finish()                         # {texture: {"file", "size", "normal", "alpha"}}, written as PNG
"""

import math

import bpy
import numpy as np
from mathutils import Matrix
from vehicle_base import args, decided, words
from vehicle_levels import Mesher, drum, light, outside
from vehicle_look import Materials
from vehicle_read import Soup, load
from vehicle_solid import hull
from vehicle_tone import tones
from vehicle_what import classes

UNITS = ((1, "metres"), (0.01, "centimetres"), (0.001, "millimetres"), (0.0254, "inches"), (100, "hundreds of metres"))


class Brought:
    def __init__(self, file, name, car, bone, objects=None):
        """`objects` instead of a file: what the forge drew itself."""
        if file is not None:
            before = set(bpy.data.objects)
            load(file, keep=True)
            objects = [o for o in bpy.data.objects if o not in before]
            # a scene often comes with a floor or a camera
            objects = [o for o in objects if not any(w in words(o.name).split() for w in ("ground", "backdrop", "collision", "ucx", "shadow"))]
        self.s, self.name, self.car, self.bone = Soup(objects), name, car, bone
        for o in objects:
            bpy.data.objects.remove(o)
        self.s.weld()
        said = decided.pop("paint", None)
        cls = classes(self.s, ["body"] * len(self.s.objects))
        self.paint = decided.pop("paint", None)
        decided.update({"paint": said} if said else {})
        self.s.cls = np.array(cls, dtype=object)[self.s.M]
        self.s.part = np.full(len(self.s.P), bone, dtype=object)
        self.mats = Materials(self.s, name, file)

    @property
    def size(self):
        a, b = self.s.box()
        return b - a

    def units(self, most):
        """Models come in all units: the first one that makes a sensible size."""
        now = float(self.size.max())
        for f, unit in UNITS:
            if 0.03 <= now * f <= most:
                if f != 1:
                    self.s.transform(Matrix.Scale(f, 4))
                    return f"the file counts in {unit}"
                return ""
        raise ValueError(f"the model is {now:.3g} m large: scale it to its real size in metres first")

    def fit(self, low, high, at=None, grow=False):
        """Leave it where it is when it was modelled on this car. Else its middle goes to `at`, or to the middle of the box low to high;
        `grow` also makes it as large as that box."""
        said = [self.units(12)]
        low, high = np.array(low, float), np.array(high, float)
        a, b = self.s.box()
        mine, there = b - a, high - low
        inside = ((a + b) / 2 > low - 0.15).all() and ((a + b) / 2 < high + 0.15).all()
        if at is None and inside and mine.max() < 1.6 * there.max() + 0.2:
            return "; ".join([x for x in said if x] + ["it stays where it was modelled"])
        if grow:
            k = float(there.max() / max(mine.max(), 1e-6))
            if abs(k - 1) > 0.1:
                self.s.transform(Matrix.Scale(k, 4))
                said.append(f"made {k:.3g} times as large, to the size of the old one")
        a, b = self.s.box()
        to = np.array(at, float) if at is not None else (low + high) / 2
        self.s.move(to - (a + b) / 2)
        said.append(f"its middle was put at {', '.join(f'{x:.2f}' for x in to)}")
        return "; ".join(x for x in said if x)

    def levels(self, build, total):
        """Shares that keep a small part whole near by and cheap far away."""
        hi = min(1, 30000 / total)
        near = {
            "very_high": hi,
            "high": min(hi, max(8000 / total, 0.35 * hi)),
            "medium": min(hi, max(0.3 * hi, 300 / total)),
            "low": min(hi, max(0.08 * hi, 80 / total)),
        }
        return {k: build(k, v) for k, v in near.items()}

    def meshes(self, origin=0, very_high=True):
        s, ids = self.s, np.arange(len(self.s.P))
        mesher = Mesher(s, self.mats)
        if box := self.car.box():
            mesher.lo, mesher.hi = box
        mesher.shade = tones(s, light(s), outside(s, ids), body=False)
        out = self.levels(lambda k, share: mesher.build(f"{self.name}_{k}", ids, self.bone, origin, share), len(ids))
        if not very_high:
            out["high"] = out.pop("very_high") if len(out["very_high"].polygons) <= 20000 else out["high"]
        return out

    def hull(self, most=20):
        return hull(self.s.P.reshape(-1, 3), most)

    def finish(self):
        return self.mats.finish()

    # ---- wheels --------------------------------------------------------------------------------------------------------------------

    def as_wheel(self, radius, flip=False):
        """Turn it to a wheel of the left side: axle across, the good side out. -> what was done"""
        size = self.size
        axle = int(size.argmin())
        others = np.delete(size, axle)
        if others.min() < 0.9 * others.max():
            raise ValueError(
                f"this is not one wheel: seen from the side it is {others.max():.2f} by {others.min():.2f}. Save a single wheel, its axle along x, y or z, as a file"
            )
        turn = {0: Matrix(), 1: Matrix.Rotation(math.pi / 2, 4, "Z"), 2: Matrix.Rotation(math.pi / 2, 4, "Y")}[axle]
        self.s.transform(turn)
        a, b = self.s.box()
        self.s.move(-(a + b) / 2)
        k = radius / (others.max() / 2)
        self.s.transform(Matrix.Scale(k, 4))
        s, r = self.s, np.hypot(*self.s.centre[:, 1:].T)
        if not (s.cls == "tire").any():  # the outer ring is rubber
            s.cls[(r > 0.72 * radius)] = "tire"
        s.cls[(r <= 0.72 * radius) & np.isin(s.cls, ("plain", "paint", "paint2"))] = "rim"
        face = np.cross(s.P[:, 1] - s.P[:, 0], s.P[:, 2] - s.P[:, 0])
        spokes = (r < 0.6 * radius) & (np.abs(face[:, 0]) > 0.5 * np.linalg.norm(face, axis=1))
        side = float(np.average(s.centre[spokes, 0], weights=np.abs(face[spokes, 0]) + 1e-12)) if spokes.any() else 0
        if (side > 0) != bool(flip):  # the spokes stand near the outer side
            s.transform(Matrix.Rotation(math.pi, 4, "Z"))
        s.part[:] = "wheel_lf"
        return f"{'turned, ' if axle else ''}scaled {k:.3g} times to a radius of {radius:.3f} m"

    def wheel_meshes(self):
        s, ids = self.s, np.arange(len(self.s.P))
        mesher = Mesher(s, self.mats)
        a, b = s.box()
        caps = {"very_high": 12000, "high": 3500, "medium": 900}
        out = {k: mesher.build(f"{self.name}_{k}", ids, "wheel_lf", 0, min(1, c / len(ids))) for k, c in caps.items()}
        soup = drum(s, ids, {"radius": float(b[2]), "width": float(b[0] - a[0]), "centre": (0, 0, 0)})
        out["low"] = Mesher(soup, self.mats).build(f"{self.name}_low", np.arange(len(soup.P)), "wheel_lf", 0, 1, True)
        return out


def options(row):
    """Settings of one part (paint, paint2, directx) for the modules that read the job."""
    for k in ("paint", "paint2", "directx"):
        args[k] = row.get(k)
