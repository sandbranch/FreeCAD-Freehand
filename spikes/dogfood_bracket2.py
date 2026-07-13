"""Dogfooding pass 2 (2026-07-13): pass 1 (dogfood_bracket.py) found no bugs
but CLAUDE.md flagged it as still box-derived/orthogonal-only - "worth
another pass with a less box-like starting shape". This one deliberately
targets two things pass 1 didn't touch:

1. A push-pull target face whose normal is NOT axis-aligned (a diagonal
   face created by a PartDesign::Chamfer on an outer corner) - stresses
   BRepFeat_MakePrism's direction handling beyond the X/Y/Z cases every
   prior spike/test used.
2. A push-pull target face that sits right next to genuinely curved
   geometry elsewhere in the same shape (a PartDesign::Fillet on the
   L-bracket's inner concave corner) - stresses face-matching
   (centroid+normal) and removeSplitter() against a shape that isn't
   uniformly flat everywhere, without violating the v1 planar-only scope
   (the push-pull TARGET face stays planar; only its neighbor is curved).

Base shape: an L-bracket (Sketch + Pad), chamfered on one outer corner,
filleted on the inner corner - built via ordinary PartDesign the same way
a real user would, then Body.Tip (the Fillet feature) is what PushPull
chains onto, exactly like a user picking up an existing part to keep
refining. Volumes are checked via the self-consistent "delta = distance *
target-face-area" identity (confirmed exact for axis-aligned cases in
earlier tests) rather than a hand-derived absolute number, since hand-
deriving the exact volume of a chamfered+filleted L-bracket is itself
error-prone and beside the point - what's being tested is PushPull's
prism math, not FreeCAD's native Chamfer/Fillet volumes.

Run with: flatpak run org.freecad.FreeCAD spikes/dogfood_bracket2.py
"""
import os
import sys
import time
import traceback

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import FreeCAD as App
import FreeCADGui as Gui
import Part as PartMod
from PySide import QtGui

SCRATCH = os.path.dirname(os.path.abspath(__file__))
out = open(os.path.join(SCRATCH, "dogfood2_out.txt"), "w")


def log(*a):
    out.write(" ".join(str(x) for x in a) + "\n")
    out.flush()


def push_pull_via_gui(doc, obj, face_name, distance):
    Gui.Selection.clearSelection()
    Gui.Selection.addSelection(doc.Name, obj.Name, face_name)
    QtGui.QInputDialog.getDouble = staticmethod(lambda *a, **k: (distance, True))
    Gui.runCommand("PushPull_PushPullFace")
    doc.recompute()


def vertical_edge_at(shape, x, y, height, tol=1e-3):
    """Find the 'EdgeN' name of the vertical (pad-direction) edge whose
    base sits at sketch point (x, y) - used to target Chamfer/Fillet at a
    specific corner, the same way a user would click that edge."""
    for i, e in enumerate(shape.Edges):
        vs = e.Vertexes
        if len(vs) != 2:
            continue
        p0, p1 = vs[0].Point, vs[1].Point
        lo, hi = (p0, p1) if p0.z < p1.z else (p1, p0)
        if abs(lo.z) < tol and abs(hi.z - height) < tol and \
           abs(lo.x - x) < tol and abs(lo.y - y) < tol and \
           abs(hi.x - x) < tol and abs(hi.y - y) < tol:
            return f"Edge{i + 1}"
    return None


def find_diagonal_face(shape):
    """A vertical, planar, non-axis-aligned face - the chamfer bevel."""
    for i, f in enumerate(shape.Faces):
        if not isinstance(f.Surface, PartMod.Plane):
            continue
        n = f.normalAt(0, 0)
        if abs(n.z) > 0.1:
            continue
        if abs(n.x) < 0.2 or abs(n.y) < 0.2:
            continue
        return f"Face{i + 1}", f.Area
    return None, None


def find_face(shape, normal, x_range=None):
    for i, f in enumerate(shape.Faces):
        if not isinstance(f.Surface, PartMod.Plane):
            continue
        n = f.normalAt(0, 0)
        if n.dot(normal) < 0.99:
            continue
        c = f.CenterOfMass
        if x_range is not None and not (x_range[0] <= c.x <= x_range[1]):
            continue
        return f"Face{i + 1}", f.Area
    return None, None


try:
    log("GuiUp:", App.GuiUp)
    import InitGui  # noqa: F401
    Gui.activateWorkbench("PushPullWorkbench")

    doc = App.newDocument("DogfoodBracket2")
    body = doc.addObject("PartDesign::Body", "Body")
    sketch = body.newObject("Sketcher::SketchObject", "Sketch")
    sketch.AttachmentSupport = [(doc.getObject("XY_Plane"), "")]
    sketch.MapMode = "FlatFace"
    # L-bracket: long leg (0,0)-(30,0)-(30,10)-(10,10), short leg up to
    # (10,25)-(0,25). (10,10) is the inner CONCAVE corner (fillet target).
    pts = [(0, 0), (30, 0), (30, 10), (10, 10), (10, 25), (0, 25)]
    for i in range(len(pts)):
        x0, y0 = pts[i]
        x1, y1 = pts[(i + 1) % len(pts)]
        sketch.addGeometry(PartMod.LineSegment(App.Vector(x0, y0, 0), App.Vector(x1, y1, 0)), False)
    doc.recompute()

    H = 8
    pad = body.newObject("PartDesign::Pad", "Pad")
    pad.Profile = sketch
    pad.Length = H
    doc.recompute()
    log("Pad (L-bracket) built: valid:", pad.Shape.isValid(), "vol:", pad.Shape.Volume, "(expect 3600 = 450*8)")

    # Chamfer the OUTER convex corner at (30,0) - creates a new diagonal
    # (non-axis-aligned) planar face, the op-1 target.
    edge = vertical_edge_at(pad.Shape, 30, 0, H)
    log("Chamfer target edge (corner 30,0):", edge)
    chamfer = body.newObject("PartDesign::Chamfer", "Chamfer")
    chamfer.Base = (pad, [edge])
    chamfer.Size = 4.0
    doc.recompute()
    log("Chamfer applied: valid:", chamfer.Shape.isValid(), "vol:", chamfer.Shape.Volume, "(measured, not hand-derived)")

    # Fillet the INNER concave corner at (10,10) - genuinely curved
    # geometry next to (not on) the op-2 push-pull target face.
    edge2 = vertical_edge_at(chamfer.Shape, 10, 10, H)
    log("Fillet target edge (corner 10,10):", edge2)
    fillet = body.newObject("PartDesign::Fillet", "Fillet")
    fillet.Base = (chamfer, [edge2])
    fillet.Radius = 3.0
    doc.recompute()
    log("Fillet applied: valid:", fillet.Shape.isValid(), "vol:", fillet.Shape.Volume, "(measured, not hand-derived)")
    log("body.Tip:", body.Tip.Name, "(expect Fillet - this is what PushPull chains onto)")

    Gui.ActiveDocument = Gui.getDocument(doc.Name)
    Gui.ActiveDocument.ActiveView.viewAxonometric()
    Gui.SendMsgToActiveView("ViewFit")

    log("\n=== op 1: push the DIAGONAL chamfer face (non-axis-aligned direction) ===")
    base_vol = fillet.Shape.Volume
    face_name, area = find_diagonal_face(fillet.Shape)
    log("target face:", face_name, "area:", area)
    if face_name is None:
        raise RuntimeError("could not locate diagonal chamfer face - geometry assumption wrong")
    distance = 3.0
    push_pull_via_gui(doc, fillet, face_name, distance)
    pp1 = doc.getObject("PushPull")
    expected = base_vol + distance * area
    log("pp1: valid:", pp1.Shape.isValid(), "vol:", pp1.Shape.Volume,
        f"(expect ~{expected:.3f} = {base_vol:.3f} + {distance}*{area:.3f})")
    assert pp1.Shape.isValid()
    assert abs(pp1.Shape.Volume - expected) < 0.05, "op1 volume off by more than float noise"
    log("pp1 BaseFeature:", pp1.BaseFeature.Name, "(expect Fillet)")

    log("\n=== op 2: pull the face adjoining the FILLET (curved neighbor) ===")
    base_vol = pp1.Shape.Volume
    face_name, area = find_face(pp1.Shape, App.Vector(0, 1, 0), x_range=(10, 30))
    log("target face:", face_name, "area:", area)
    if face_name is None:
        raise RuntimeError("could not locate fillet-adjacent face - geometry assumption wrong")
    distance = -2.0
    push_pull_via_gui(doc, pp1, face_name, distance)
    pp2 = doc.getObject("PushPull001")
    expected = base_vol + distance * area
    log("pp2: valid:", pp2.Shape.isValid(), "vol:", pp2.Shape.Volume,
        f"(expect ~{expected:.3f} = {base_vol:.3f} + ({distance})*{area:.3f})")
    assert pp2.Shape.isValid()
    assert abs(pp2.Shape.Volume - expected) < 0.05, "op2 volume off by more than float noise"

    log("\n=== op 3: push the outer straight face (partially clipped by the chamfer) ===")
    base_vol = pp2.Shape.Volume
    face_name, area = find_face(pp2.Shape, App.Vector(1, 0, 0))
    log("target face:", face_name, "area:", area)
    if face_name is None:
        raise RuntimeError("could not locate outer x=30 face - geometry assumption wrong")
    distance = 2.0
    push_pull_via_gui(doc, pp2, face_name, distance)
    pp3 = doc.getObject("PushPull002")
    expected = base_vol + distance * area
    log("pp3: valid:", pp3.Shape.isValid(), "vol:", pp3.Shape.Volume,
        f"(expect ~{expected:.3f} = {base_vol:.3f} + {distance}*{area:.3f})")
    assert pp3.Shape.isValid()
    assert abs(pp3.Shape.Volume - expected) < 0.05, "op3 volume off by more than float noise"

    log("\nbody.Tip:", body.Tip.Name, "(expect PushPull002)")
    log("Final face count:", len(pp3.Shape.Faces))

    Gui.SendMsgToActiveView("ViewFit")
    Gui.updateGui()
    time.sleep(1)
    img = os.path.join(SCRATCH, "dogfood_bracket2.png")
    Gui.ActiveDocument.ActiveView.saveImage(img, 1200, 800, "White")
    log("Saved screenshot:", img)
    log("\nAll assertions passed. Done.")
except Exception:
    log(traceback.format_exc())
finally:
    out.close()
    os._exit(0)
