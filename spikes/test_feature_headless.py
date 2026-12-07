"""Headless smoke test for freehand.feature.PushPullFeature - exercises the
real PartDesign::FeaturePython object lifecycle (create, execute, recompute,
change a property and recompute again) without needing the GUI/toolbar.
Covers both Body-wrapping paths from CLAUDE.md Spike 4: wrapping a loose
solid into a new Body, and chaining a second push-pull onto an existing
Body's Tip without creating a second Body. Also covers the geometric
face-matching fix (CLAUDE.md Spike 4's "Dead end: TNP crashes" +
face-reference stability work): faces are now found by centroid+normal, not
by a positional index that BRepFeat_MakePrism doesn't preserve.

Run with: flatpak run --command=freecadcmd org.freecad.FreeCAD test_feature_headless.py
(or any other freecadcmd, e.g. an extracted AppImage - see CI workflow).

Asserts on every checked value, not just prints - an uncaught AssertionError
here is what makes CI able to detect a regression, not just a human eyeballing
console output.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import FreeCAD as App
from freehand.feature import make_push_pull


def top_face(shape):
    for f in shape.Faces:
        if f.normalAt(0, 0).z > 0.99:
            return f
    return None


doc = App.newDocument("PushPullTest")
box = doc.addObject("Part::Box", "Box")
box.Length = 10
box.Width = 10
box.Height = 10
doc.recompute()

pp = make_push_pull(doc, box, top_face(box.Shape), 5.0)
doc.recompute()
print("after push +5: valid=", pp.Shape.isValid(), "vol=", pp.Shape.Volume, "(expect 1500)")
assert pp.Shape.isValid()
assert abs(pp.Shape.Volume - 1500) < 1e-6
print("pp.TypeId:", pp.TypeId, "(expect PartDesign::FeaturePython)")
assert pp.TypeId == "PartDesign::FeaturePython"

body = pp.getParentGeoFeatureGroup()
print("pp landed in a Body:", body.Name if body else None, body.TypeId if body else None)
assert body is not None and body.TypeId == "PartDesign::Body"
print("Body.Tip:", body.Tip.Name, "(expect PushPull)")
assert body.Tip.Name == "PushPull"

pp.Distance = -3.0
doc.recompute()
print("after edit to -3 (pull): valid=", pp.Shape.isValid(), "vol=", pp.Shape.Volume, "(expect 700)")
assert pp.Shape.isValid()
assert abs(pp.Shape.Volume - 700) < 1e-6

# Chaining a second push-pull should reuse the same Body (not create a
# second one) and chain onto the existing Tip - the object the user
# selects a face on is body.Tip's shape, since that's the only thing
# auto-visibility exposes. top_face() re-finds the face by geometry each
# time rather than assuming a stable index (see CLAUDE.md Spike 4 -
# BRepFeat_MakePrism reorders faces across operations).
pp3 = make_push_pull(doc, pp, top_face(pp.Shape), 2.0)
doc.recompute()
print("second push-pull's Body:", pp3.getParentGeoFeatureGroup().Name, "(expect same Body, not a new one)")
print("same Body object?", pp3.getParentGeoFeatureGroup() is body)
assert pp3.getParentGeoFeatureGroup() is body
print("after chained push +2: valid=", pp3.Shape.isValid(), "vol=", pp3.Shape.Volume, "(expect 900)")
assert pp3.Shape.isValid()
assert abs(pp3.Shape.Volume - 900) < 1e-6
print("Body.Tip:", body.Tip.Name, "(expect PushPull001, the second one)")
assert body.Tip.Name == "PushPull001"

# error path: a PULL deeper than the material (Spike 2's empty-shape case -
# pushing outward has no such limit, only cutting into finite material does)
# should be rejected with ValueError rather than silently committed.
pp2 = make_push_pull(doc, pp3, top_face(pp3.Shape), -1000.0)
n = doc.recompute()
print("recompute() returned:", n, "(objects recomputed)")
print("pp2.State:", pp2.State)
print("pp2 has an error?", pp2.isError() if hasattr(pp2, "isError") else "no isError()")
print("pp2.Shape.Faces:", len(pp2.Shape.Faces))
assert "Invalid" in pp2.State
assert len(pp2.Shape.Faces) == 0

print("\n=== upstream-edit stability (geometric matching, not FaceIndex) ===")
# The real-world trigger for face-reference instability isn't just chained
# ops reordering faces (already covered above) - it's editing an EARLIER
# feature's own parameters, which legitimately moves the target face's
# centroid. A positional FaceIndex would have no way to know whether index N
# still means "the same face" after that; geometric matching should still
# find it correctly since normal alignment narrows a single box down to one
# candidate face regardless of how far its centroid moved.
doc2 = App.newDocument("UpstreamEditTest")
box2 = doc2.addObject("Part::Box", "Box2")
box2.Length = 10
box2.Width = 10
box2.Height = 10
doc2.recompute()

ppA = make_push_pull(doc2, box2, top_face(box2.Shape), 5.0)
doc2.recompute()
print("initial push +5 on 10x10x10 box: vol=", ppA.Shape.Volume, "(expect 1500)")
assert abs(ppA.Shape.Volume - 1500) < 1e-6

box2.Length = 20
doc2.recompute()
print("after upstream box2.Length -> 20: valid=", ppA.Shape.isValid(),
      "vol=", ppA.Shape.Volume, "(expect 3000 = 20*10*15, NOT still-1500 or garbage)")
assert ppA.Shape.isValid()
assert abs(ppA.Shape.Volume - 3000) < 1e-6

print("\nAll assertions passed.")
