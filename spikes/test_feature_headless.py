"""Headless smoke test for pushpull.feature.PushPullFeature - exercises the
real Part::FeaturePython object lifecycle (create, execute, recompute,
change a property and recompute again) without needing the GUI/toolbar.

Run with: /snap/bin/freecad.cmd test_feature_headless.py
"""
import sys
import os

sys.path.insert(0, "/home/david/code/PushPull")

import FreeCAD as App
from pushpull.feature import make_push_pull

doc = App.newDocument("PushPullTest")
box = doc.addObject("Part::Box", "Box")
box.Length = 10
box.Width = 10
box.Height = 10
doc.recompute()

top_face_index = None
for i, f in enumerate(box.Shape.Faces):
    if f.normalAt(0, 0).z > 0.99:
        top_face_index = i + 1
        break
print("top face index:", top_face_index)

pp = make_push_pull(doc, box, top_face_index, 5.0)
doc.recompute()
print("after push +5: valid=", pp.Shape.isValid(), "vol=", pp.Shape.Volume, "(expect 1500)")

pp.Distance = -3.0
doc.recompute()
print("after edit to -3 (pull): valid=", pp.Shape.isValid(), "vol=", pp.Shape.Volume, "(expect 700)")

# error path: a PULL deeper than the material (Spike 2's empty-shape case -
# pushing outward has no such limit, only cutting into finite material does)
# should be rejected with ValueError rather than silently committed.
pp2 = make_push_pull(doc, box, top_face_index, -1000.0)
n = doc.recompute()
print("recompute() returned:", n, "(objects recomputed)")
print("pp2.State:", pp2.State)
print("pp2 has an error?", pp2.isError() if hasattr(pp2, "isError") else "no isError()")
print("pp2.Shape.Faces:", len(pp2.Shape.Faces))

print("Done.")
