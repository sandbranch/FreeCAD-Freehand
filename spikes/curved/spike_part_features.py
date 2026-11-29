"""Spike 6d: FreeCAD's own Part::Thickness and Part::Offset document features
used as a curved-face push-pull (thickness: remove every face except the
target; offset: a face-only source with Fill=True), then fused/cut with the
base like the 'thick' and 'fill' approaches in spike_curved_approaches.py.
Output: spike_part_features.out
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import FreeCAD as App
import Part

from cases import CASES, expected

doc = App.newDocument("PartFeatures")


def finish(base, band_shape, d, case):
    if band_shape.isNull() or not band_shape.Solids:
        return "no solid band"
    r = (base.fuse(band_shape) if d > 0 else base.cut(band_shape)).removeSplitter()
    exp = expected(case, d)
    vol = r.Volume
    tag = f"vol={vol:.4f}" + (f" exp={exp:.4f} relerr={abs(vol - exp) / exp:.1e}" if exp else "")
    return f"valid={r.isValid()} solids={len(r.Solids)} {tag}"


for case, make in CASES:
    if case.startswith("bspline"):
        continue
    for d in (1.0, -1.0):
        base, face = make()
        src = doc.addObject("Part::Feature", f"src_{case}")
        src.Shape = base
        names = [f"Face{i + 1}" for i, f in enumerate(base.Faces) if not f.isSame(face)]
        th = doc.addObject("Part::Thickness", "Thick")
        th.Faces = (src, names)
        th.Value = d
        th.Join = "Intersection"
        fsrc = doc.addObject("Part::Feature", "face_src")
        fsrc.Shape = face
        off = doc.addObject("Part::Offset", "Off")
        off.Source = fsrc
        off.Value = d
        off.Fill = True
        doc.recompute()
        for label, obj in (("Part::Thickness", th), ("Part::Offset", off)):
            if "Invalid" in obj.State:
                msg = f"feature Invalid {obj.State}"
            else:
                try:
                    msg = finish(base, obj.Shape, d, case)
                except BaseException as e:
                    msg = f"EXC {e}"
            print(f"{case:15s} d={d:+.0f} {label:15s} {msg}")
print("SPIKE_DONE")
