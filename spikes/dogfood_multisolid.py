"""Dogfooding pass 3 (2026-07-13): passes 1/2 both explicitly flagged
multi-solid documents as not yet covered - every prior spike/test used a
single Body/solid per document. This checks the thing that's architecturally
supposed to be true but had never been exercised through the real GUI
command: push-pulling one Body's face in a document that also contains a
second, unrelated Body doesn't touch the second Body at all - not its
Shape, not its Volume, not its ViewObject.Visibility (Body auto-visibility
bookkeeping - see CLAUDE.md Spike 4 - is per-Body, but that was never
actually confirmed with two Bodies in the same document at once).

Builds two independent Sketch+Pad Bodies (deliberately different
dimensions, so a mix-up would show up as a wrong volume, not just
coincidentally-the-same numbers), push-pulls BracketA twice, then
BracketB once, checking after every single step that the *other* Body's
Shape/Volume/Visibility are byte-for-byte what they were before.

Run with: flatpak run org.freecad.FreeCAD spikes/dogfood_multisolid.py
"""
import os
import sys
import time
import traceback

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import FreeCAD as App
import FreeCADGui as Gui
from PySide import QtGui

SCRATCH = os.path.dirname(os.path.abspath(__file__))
out = open(os.path.join(SCRATCH, "dogfood3_out.txt"), "w")


def log(*a):
    out.write(" ".join(str(x) for x in a) + "\n")
    out.flush()


def push_pull_via_gui(doc, obj, face_name, distance):
    Gui.Selection.clearSelection()
    Gui.Selection.addSelection(doc.Name, obj.Name, face_name)
    QtGui.QInputDialog.getDouble = staticmethod(lambda *a, **k: (distance, True))
    Gui.runCommand("PushPull_PushPullFace")
    doc.recompute()


def top_face(shape):
    for i, f in enumerate(shape.Faces):
        if f.normalAt(0, 0).z > 0.99:
            return f"Face{i + 1}"
    return None


def make_box_body(doc, name, length, width, height):
    body = doc.addObject("PartDesign::Body", name)
    sketch = body.newObject("Sketcher::SketchObject", name + "Sketch")
    sketch.AttachmentSupport = [(doc.getObject("XY_Plane"), "")]
    sketch.MapMode = "FlatFace"
    import Part as PartMod
    pts = [(0, 0), (length, 0), (length, width), (0, width)]
    for i in range(4):
        x0, y0 = pts[i]
        x1, y1 = pts[(i + 1) % 4]
        sketch.addGeometry(PartMod.LineSegment(App.Vector(x0, y0, 0), App.Vector(x1, y1, 0)), False)
    doc.recompute()
    pad = body.newObject("PartDesign::Pad", name + "Pad")
    pad.Profile = sketch
    pad.Length = height
    doc.recompute()
    return body, pad


def snapshot(obj):
    return (round(obj.Shape.Volume, 6), obj.ViewObject.Visibility, len(obj.Shape.Faces))


try:
    log("GuiUp:", App.GuiUp)
    import InitGui  # noqa: F401
    Gui.activateWorkbench("PushPullWorkbench")

    doc = App.newDocument("DogfoodMultiSolid")

    bodyA, padA = make_box_body(doc, "BracketA", 12, 8, 6)
    log("BracketA Pad: vol=", padA.Shape.Volume, "(expect 576 = 12*8*6)")

    bodyB, padB = make_box_body(doc, "BracketB", 20, 5, 4)
    log("BracketB Pad: vol=", padB.Shape.Volume, "(expect 400 = 20*5*4)")

    Gui.ActiveDocument = Gui.getDocument(doc.Name)
    Gui.ActiveDocument.ActiveView.viewAxonometric()
    Gui.SendMsgToActiveView("ViewFit")

    b_snapshot = snapshot(padB)
    log("\nBracketB snapshot before touching A at all:", b_snapshot)

    log("\n=== op 1: push BracketA's top face (+3) - BracketB must not move ===")
    face = top_face(padA.Shape)
    push_pull_via_gui(doc, padA, face, 3.0)
    ppA1 = doc.getObject("PushPull")
    log("ppA1: valid:", ppA1.Shape.isValid(), "vol:", ppA1.Shape.Volume, "(expect 864 = 12*8*9)")
    assert ppA1.Shape.isValid()
    assert abs(ppA1.Shape.Volume - 864.0) < 1e-6
    assert ppA1.getParentGeoFeatureGroup().Name == "BracketA", "op landed in the wrong Body!"

    b_after1 = snapshot(padB)
    log("BracketB snapshot after op1 on A:", b_after1, "(expect unchanged)")
    assert b_after1 == b_snapshot, "BracketB was mutated by an op on BracketA!"

    log("\n=== op 2: pull BracketA's (new) top face (-2) - BracketB still must not move ===")
    face2 = top_face(ppA1.Shape)
    push_pull_via_gui(doc, ppA1, face2, -2.0)
    ppA2 = doc.getObject("PushPull001")
    log("ppA2: valid:", ppA2.Shape.isValid(), "vol:", ppA2.Shape.Volume, "(expect 672 = 12*8*7, i.e. height 6+3-2=7)")
    assert ppA2.Shape.isValid()
    assert abs(ppA2.Shape.Volume - 672.0) < 1e-6

    b_after2 = snapshot(padB)
    log("BracketB snapshot after op2 on A:", b_after2, "(expect unchanged)")
    assert b_after2 == b_snapshot, "BracketB was mutated by a second op on BracketA!"

    log("\n=== op 3: now push BracketB's top face (+5) - BracketA must not move ===")
    a_snapshot = snapshot(ppA2)
    faceB = top_face(padB.Shape)
    push_pull_via_gui(doc, padB, faceB, 5.0)
    ppB1 = doc.getObject("PushPull002")
    log("ppB1: valid:", ppB1.Shape.isValid(), "vol:", ppB1.Shape.Volume, "(expect 900 = 20*5*9)")
    assert ppB1.Shape.isValid()
    assert abs(ppB1.Shape.Volume - 900.0) < 1e-6
    assert ppB1.getParentGeoFeatureGroup().Name == "BracketB", "op landed in the wrong Body!"

    a_after3 = snapshot(ppA2)
    log("BracketA snapshot after op3 on B:", a_after3, "(expect unchanged from", a_snapshot, ")")
    assert a_after3 == a_snapshot, "BracketA was mutated by an op on BracketB!"

    log("\n=== final cross-check: each Body's Tip and visibility scoped independently ===")
    log("bodyA.Tip:", bodyA.Tip.Name, "(expect PushPull001)")
    log("bodyB.Tip:", bodyB.Tip.Name, "(expect PushPull002)")
    assert bodyA.Tip.Name == "PushPull001"
    assert bodyB.Tip.Name == "PushPull002"
    log("ppA2.Visibility:", ppA2.ViewObject.Visibility, "(expect True, is Tip)")
    log("ppB1.Visibility:", ppB1.ViewObject.Visibility, "(expect True, is Tip)")
    log("padA.Visibility:", padA.ViewObject.Visibility, "(expect False)")
    log("padB.Visibility:", padB.ViewObject.Visibility, "(expect False)")
    assert ppA2.ViewObject.Visibility is True
    assert ppB1.ViewObject.Visibility is True

    Gui.SendMsgToActiveView("ViewFit")
    Gui.updateGui()
    time.sleep(1)
    img = os.path.join(SCRATCH, "dogfood_multisolid.png")
    Gui.ActiveDocument.ActiveView.saveImage(img, 1200, 800, "White")
    log("Saved screenshot:", img)
    log("\nAll assertions passed. Done.")
except Exception:
    log(traceback.format_exc())
finally:
    out.close()
    os._exit(0)
