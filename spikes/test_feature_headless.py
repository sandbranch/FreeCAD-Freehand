"""Headless smoke test for pushpull.feature.PushPullFeature - exercises the
real PartDesign::FeaturePython object lifecycle (create, execute, recompute,
change a property and recompute again) without needing the GUI/toolbar.
Covers both Body-wrapping paths from CLAUDE.md Spike 4: wrapping a loose
solid into a new Body, and chaining a second push-pull onto an existing
Body's Tip without creating a second Body.

Run with: flatpak run --command=freecadcmd org.freecad.FreeCAD test_feature_headless.py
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
print("pp.TypeId:", pp.TypeId, "(expect PartDesign::FeaturePython)")

body = pp.getParentGeoFeatureGroup()
print("pp landed in a Body:", body.Name if body else None, body.TypeId if body else None)
print("Body.Tip:", body.Tip.Name, "(expect PushPull)")

pp.Distance = -3.0
doc.recompute()
print("after edit to -3 (pull): valid=", pp.Shape.isValid(), "vol=", pp.Shape.Volume, "(expect 700)")

# NOTE: BRepFeat.MakePrism does not preserve face ordering across an
# operation (confirmed via spikes/diag_faceidx.py: after the pull above,
# the top face moved from index 3 to index 6) - re-find it by normal
# rather than reusing top_face_index, or this chained push-pull would
# silently push the wrong face. Flagged in CLAUDE.md as a real open issue
# (FaceIndex-by-position is fragile) rather than worked around here.
pp_top_face_index = None
for i, f in enumerate(pp.Shape.Faces):
    if f.normalAt(0, 0).z > 0.99:
        pp_top_face_index = i + 1
        break
print("pp's top face index after the pull:", pp_top_face_index, "(NOT", top_face_index, "- ordering shifted)")

# Chaining a second push-pull should reuse the same Body (not create a
# second one) and chain onto the existing Tip - the object the user
# selects a face on is body.Tip's shape, since that's the only thing
# auto-visibility exposes.
pp3 = make_push_pull(doc, pp, pp_top_face_index, 2.0)
doc.recompute()
print("second push-pull's Body:", pp3.getParentGeoFeatureGroup().Name, "(expect same Body, not a new one)")
print("same Body object?", pp3.getParentGeoFeatureGroup() is body)
print("after chained push +2: valid=", pp3.Shape.isValid(), "vol=", pp3.Shape.Volume, "(expect 900)")
print("Body.Tip:", body.Tip.Name, "(expect PushPull001, the second one)")

# error path: a PULL deeper than the material (Spike 2's empty-shape case -
# pushing outward has no such limit, only cutting into finite material does)
# should be rejected with ValueError rather than silently committed.
pp3_top_face_index = None
for i, f in enumerate(pp3.Shape.Faces):
    if f.normalAt(0, 0).z > 0.99:
        pp3_top_face_index = i + 1
        break
pp2 = make_push_pull(doc, pp3, pp3_top_face_index, -1000.0)
n = doc.recompute()
print("recompute() returned:", n, "(objects recomputed)")
print("pp2.State:", pp2.State)
print("pp2 has an error?", pp2.isError() if hasattr(pp2, "isError") else "no isError()")
print("pp2.Shape.Faces:", len(pp2.Shape.Faces))

print("Done.")
