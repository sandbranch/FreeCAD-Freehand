"""Headless regression test for curved-face push-pull (CLAUDE.md Spike 6).

Exercises the real PartDesign::FeaturePython lifecycle through
make_push_pull() on cylindrical, conical, spherical and toroidal faces, with
analytic volume checks, plus: a hole made the way a user would (Sketch +
Pad + Pocket in a Body), a placed and rotated cylinder, an upstream radius
edit that the face reference must follow, chained ops, a counterbore (two
concentric faces the reference must tell apart), and the refusals (fillet,
radius collapsing to zero, B-spline face).

Run with: flatpak run --command=FreeCADCmd org.freecad.FreeCAD spikes/test_curved_headless.py
(or any other freecadcmd, e.g. an extracted AppImage - see CI workflow).

freecadcmd exits 0 even on an uncaught exception, so the pass signal is the
final "All assertions passed." line (see CLAUDE.md "CI").
"""
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import FreeCAD as App
import Part
import Sketcher

from freehand.feature import make_push_pull
from freehand.placement import global_placement

V = App.Vector
PI = math.pi


def face_of(shape, cls, pick=None):
    fs = [f for f in shape.Faces if isinstance(f.Surface, cls)]
    assert fs, f"no {cls.__name__} face"
    return pick(fs) if pick else fs[0]


def check(label, obj, expected, rel=1e-9):
    shape = obj.Shape   # capture once (CLAUDE.md "CI extended" gotcha 2)
    vol = shape.Volume
    print(f"{label}: valid={shape.isValid()} vol={vol:.6f} expected={expected:.6f}")
    assert shape.isValid(), label
    assert len(shape.Solids) == 1, label
    assert abs(vol - expected) <= rel * expected, f"{label}: {vol} != {expected}"
    return shape


def frustum(r1, r2, h):
    return PI * h / 3 * (r1 * r1 + r1 * r2 + r2 * r2)


doc = App.newDocument("CurvedPushPullTest")

print("=== cylinder boss: push +1, edit to pull -2, then upstream radius edit ===")
cyl = doc.addObject("Part::Cylinder", "Cyl")
cyl.Radius = 5
cyl.Height = 10
doc.recompute()
pp = make_push_pull(doc, cyl, face_of(cyl.Shape, Part.Cylinder), 1.0)
doc.recompute()
assert pp.TargetSurface == "Cylinder"
check("boss +1", pp, PI * 36 * 10)
body = pp.getParentGeoFeatureGroup()
assert body is not None and body.TypeId == "PartDesign::Body"
pp.Distance = -2.0
doc.recompute()
check("boss edited to -2", pp, PI * 9 * 10)
cyl.Radius = 8
doc.recompute()
check("upstream radius 5 -> 8, push-pull follows", pp, PI * 36 * 10)

print("\n=== chained: second push-pull on the result's cylinder face ===")
pp2 = make_push_pull(doc, pp, face_of(pp.Shape, Part.Cylinder), 0.5)
doc.recompute()
assert pp2.getParentGeoFeatureGroup() is body
assert body.Tip is pp2
check("chained +0.5", pp2, PI * 6.5 ** 2 * 10)

print("\n=== hole the way a user makes one: Sketch + Pad + Sketch + Pocket ===")
doc2 = App.newDocument("CurvedPocketTest")
b2 = doc2.addObject("PartDesign::Body", "Body")
sk = b2.newObject("Sketcher::SketchObject", "Sketch")
sk.AttachmentSupport = (doc2.getObject("XY_Plane"), [""])
sk.MapMode = "FlatFace"
pts = [V(0, 0, 0), V(40, 0, 0), V(40, 30, 0), V(0, 30, 0)]
for i in range(4):
    sk.addGeometry(Part.LineSegment(pts[i], pts[(i + 1) % 4]))
for i in range(4):
    sk.addConstraint(Sketcher.Constraint("Coincident", i, 2, (i + 1) % 4, 1))
pad = b2.newObject("PartDesign::Pad", "Pad")
pad.Profile = sk
pad.Length = 8
doc2.recompute()
top = [f for f in pad.Shape.Faces if f.normalAt(0, 0).z > 0.99][0]
sk2 = b2.newObject("Sketcher::SketchObject", "HoleSketch")
top_name = "Face" + str([i for i, f in enumerate(pad.Shape.Faces) if f.isSame(top)][0] + 1)
sk2.AttachmentSupport = (pad, [top_name])
sk2.MapMode = "FlatFace"
doc2.recompute()
# circle centred at global (20, 15), radius 4, in the sketch's own frame
centre_local = global_placement(sk2).inverse().multVec(V(20, 15, 8))
sk2.addGeometry(Part.Circle(V(centre_local.x, centre_local.y, 0), V(0, 0, 1), 4))
pocket = b2.newObject("PartDesign::Pocket", "Pocket")
pocket.Profile = sk2
pocket.Type = "ThroughAll"
doc2.recompute()
base_vol = 40 * 30 * 8
check("pocketed plate", pocket, base_vol - PI * 16 * 8)
hole = face_of(pocket.Shape, Part.Cylinder)
pph = make_push_pull(doc2, pocket, hole, -1.5)
doc2.recompute()
assert pph.getParentGeoFeatureGroup() is b2, "should chain onto the existing Body"
assert pph.BaseFeature is pocket
check("hole pulled 1.5 (r 4 -> 5.5)", pph, base_vol - PI * 5.5 ** 2 * 8)
pph.Distance = 2.0
doc2.recompute()
check("hole edited to push 2 (r 4 -> 2)", pph, base_vol - PI * 4 * 8)

print("\n=== placed and rotated cylinder (Placement must be honoured) ===")
pc = doc.addObject("Part::Cylinder", "PlacedCyl")
pc.Radius = 3
pc.Height = 12
pc.Placement = App.Placement(V(7, -4, 2), App.Rotation(V(1, 1, 0), 37))
doc.recompute()
ppp = make_push_pull(doc, pc, face_of(pc.Shape, Part.Cylinder), 1.25)
doc.recompute()
check("placed cylinder +1.25", ppp, PI * 4.25 ** 2 * 12)
# The result must stay where the cylinder was, not jump to the origin (the
# Body wrapper drops the source's Placement; feature.py compensates).
pbody = ppp.getParentGeoFeatureGroup()
glob = ppp.Shape.transformed(pbody.Placement.toMatrix())
src_axis_pt = pc.Placement.multVec(V(0, 0, 6))
gcyl = face_of(glob, Part.Cylinder)
off_axis = (src_axis_pt - V(gcyl.Surface.Center)).cross(V(gcyl.Surface.Axis)).Length
print("placed: result axis distance from the source axis:", off_axis, "radius", gcyl.Surface.Radius)
assert off_axis < 1e-9 and abs(gcyl.Surface.Radius - 4.25) < 1e-9

print("\n=== placed box, planar path (same Placement bug, planar side) ===")
pb = doc.addObject("Part::Box", "PlacedBox")
pb.Length = pb.Width = pb.Height = 10
pb.Placement = App.Placement(V(7, -4, 2), App.Rotation(V(1, 1, 0), 37))
doc.recompute()
gtop = max(pb.Shape.Faces, key=lambda f: f.normalAt(0, 0).dot(pb.Placement.Rotation.multVec(V(0, 0, 1))))
ppb = make_push_pull(doc, pb, gtop, 5.0)
doc.recompute()
check("placed box top +5", ppb, 1500)
gb = ppb.Shape.transformed(ppb.getParentGeoFeatureGroup().Placement.toMatrix())
far = pb.Placement.multVec(V(5, 5, 15))
print("placed box: point 5 above the old top is on the result:", gb.isInside(far, 1e-6, True))
assert gb.isInside(far, 1e-6, True)

print("\n=== cone: neighbours (caps) stay planar, radius grows by d/cos(alpha) ===")
cone = doc.addObject("Part::Cone", "Cone")
cone.Radius1 = 6
cone.Radius2 = 2
cone.Height = 8
doc.recompute()
k = 0.75 / math.cos(math.atan(4 / 8))
ppc = make_push_pull(doc, cone, face_of(cone.Shape, Part.Cone), 0.75)
doc.recompute()
check("cone +0.75", ppc, frustum(6 + k, 2 + k, 8))

print("\n=== hemisphere: pull 1 ===")
sph = doc.addObject("Part::Sphere", "Sph")
sph.Radius = 5
sph.Angle1 = 0
doc.recompute()
pps = make_push_pull(doc, sph, face_of(sph.Shape, Part.Sphere), -1.0)
doc.recompute()
check("hemisphere -1", pps, 2 / 3 * PI * 64)

print("\n=== torus: push 0.5 ===")
tor = doc.addObject("Part::Torus", "Tor")
tor.Radius1 = 10
tor.Radius2 = 2
doc.recompute()
ppt = make_push_pull(doc, tor, face_of(tor.Shape, Part.Toroid), 0.5)
doc.recompute()
check("torus +0.5", ppt, 2 * PI * PI * 10 * 2.5 ** 2)

print("\n=== counterbore: the reference must pick the right one of two coaxial holes ===")
cb = Part.makeBox(30, 30, 10).cut(Part.makeCylinder(3, 10, V(15, 15, 0)))
cb = cb.cut(Part.makeCylinder(6, 4, V(15, 15, 6)))
cbf = doc.addObject("Part::Feature", "Counterbore")
cbf.Shape = cb
doc.recompute()
small = face_of(cbf.Shape, Part.Cylinder, lambda fs: min(fs, key=lambda f: f.Surface.Radius))
ppcb = make_push_pull(doc, cbf, small, -1.0)
doc.recompute()
exp_cb = 9000 - PI * 16 * 6 - PI * 36 * 4
shape_cb = check("counterbore: small hole r 3 -> 4", ppcb, exp_cb)
radii = sorted(round(f.Surface.Radius, 9) for f in shape_cb.Faces if isinstance(f.Surface, Part.Cylinder))
print("cylinder radii after:", radii, "(expect [4.0, 6.0])")
assert radii == [4.0, 6.0]

print("\n=== refusals land in Invalid state, never a wrong shape ===")
fbox = doc.addObject("Part::Box", "FBox")
fbox.Length = fbox.Width = fbox.Height = 20
doc.recompute()
fil = doc.addObject("Part::Fillet", "Fillet")
fil.Base = fbox
fil.Edges = [(1, 3.0, 3.0)]
fbox.Visibility = False
doc.recompute()
ppf = make_push_pull(doc, fil, face_of(fil.Shape, Part.Cylinder), 1.0)
doc.recompute()
print("fillet push State:", ppf.State)
assert "Invalid" in ppf.State
assert len(ppf.Shape.Faces) == 0

bc = doc.addObject("Part::Cylinder", "Collapse")
bc.Radius = 2
bc.Height = 5
doc.recompute()
ppx = make_push_pull(doc, bc, face_of(bc.Shape, Part.Cylinder), -2.0)
doc.recompute()
print("radius-collapse State:", ppx.State)
assert "Invalid" in ppx.State

loft = Part.makeLoft([Part.Wire(Part.makeCircle(5)), Part.Wire(Part.Ellipse(V(0, 0, 10), 6, 3).toShape())], True)
lf = doc.addObject("Part::Feature", "Loft")
lf.Shape = loft
doc.recompute()
n_before = len(doc.Objects)
try:
    make_push_pull(doc, lf, face_of(lf.Shape, Part.BSplineSurface), 0.3)
    raise AssertionError("B-spline face should be refused at creation")
except ValueError as e:
    print("B-spline refused:", e)
assert len(doc.Objects) == n_before, "a refusal must not leave objects behind"

print("\n=== planar path untouched; pre-curved documents (no TargetSurface) still recompute ===")
pbox = doc.addObject("Part::Box", "PBox")
pbox.Length = pbox.Width = pbox.Height = 10
doc.recompute()
top = [f for f in pbox.Shape.Faces if f.normalAt(0, 0).z > 0.99][0]
ppl = make_push_pull(doc, pbox, top, 5.0)
doc.recompute()
assert ppl.TargetSurface == "Plane"
check("planar +5", ppl, 1500)
for prop in ("TargetSurface", "TargetAxis", "TargetRadius"):
    ppl.removeProperty(prop)
ppl.Distance = 3.0
doc.recompute()
check("planar, old-style properties, +3", ppl, 1300)

print("\nAll assertions passed.")
