"""Real-world dogfooding pass (2026-07-13): drives the actual GUI command
path (Gui.Selection + Gui.runCommand("PushPull_PushPullFace"), same as
gui_verify_body_wrap.py's approach - no OS-level mouse/keyboard automation
available in this environment) on a scenario the existing spikes/tests never
covered: starting from a real Sketch-based PartDesign::Pad already sitting in
a Body, not a loose Part::Box that PushPull has to auto-wrap. This exercises
the "body is not None and body.TypeId == PartDesign::Body -> chain straight
onto body.Tip" branch of _body_and_base_object() in feature.py for the first
time via the real GUI command, and does three consecutive real-feeling
push/pulls (push top, cut a side notch, push the other side) rather than a
single synthetic op, to look for anything that only shows up with more
realistic, chained, mixed-direction usage.

Run with: flatpak run org.freecad.FreeCAD spikes/dogfood_bracket.py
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
out = open(os.path.join(SCRATCH, "dogfood_out.txt"), "w")


def log(*a):
    out.write(" ".join(str(x) for x in a) + "\n")
    out.flush()


def push_pull_via_gui(doc, obj, face_name, distance):
    Gui.Selection.clearSelection()
    Gui.Selection.addSelection(doc.Name, obj.Name, face_name)
    active = Gui.isCommandActive("PushPull_PushPullFace")
    QtGui.QInputDialog.getDouble = staticmethod(lambda *a, **k: (distance, True))
    Gui.runCommand("PushPull_PushPullFace")
    doc.recompute()
    return active


def face_by_normal(shape, direction, sign=1):
    best, best_pos = None, None
    for i, f in enumerate(shape.Faces):
        n = f.normalAt(0, 0)
        if n.dot(direction) < 0.99:
            continue
        pos = f.CenterOfMass.dot(direction) * sign
        if best is None or pos > best_pos:
            best, best_pos, idx = f, pos, i
    return f"Face{idx + 1}" if best is not None else None


try:
    log("GuiUp:", App.GuiUp)
    import InitGui  # noqa: F401
    Gui.activateWorkbench("PushPullWorkbench")

    doc = App.newDocument("DogfoodBracket")
    body = doc.addObject("PartDesign::Body", "Body")
    sketch = body.newObject("Sketcher::SketchObject", "Sketch")
    sketch.AttachmentSupport = [(doc.getObject("XY_Plane"), "")]
    sketch.MapMode = "FlatFace"
    import Part as PartMod
    sketch.addGeometry(PartMod.LineSegment(App.Vector(0, 0, 0), App.Vector(20, 0, 0)), False)
    sketch.addGeometry(PartMod.LineSegment(App.Vector(20, 0, 0), App.Vector(20, 10, 0)), False)
    sketch.addGeometry(PartMod.LineSegment(App.Vector(20, 10, 0), App.Vector(0, 10, 0)), False)
    sketch.addGeometry(PartMod.LineSegment(App.Vector(0, 10, 0), App.Vector(0, 0, 0)), False)
    doc.recompute()

    pad = body.newObject("PartDesign::Pad", "Pad")
    pad.Profile = sketch
    pad.Length = 8
    doc.recompute()
    log("Pad built via ordinary PartDesign workflow (Sketch+Pad), not PushPull:")
    log("  pad.Shape valid:", pad.Shape.isValid(), "vol:", pad.Shape.Volume, "(expect 1600 = 20*10*8)")
    log("  body.Tip:", body.Tip.Name, "(expect Pad)")

    Gui.ActiveDocument = Gui.getDocument(doc.Name)
    Gui.ActiveDocument.ActiveView.viewAxonometric()
    Gui.SendMsgToActiveView("ViewFit")

    log("\n=== op 1: push the TOP face of the native Pad (Body already exists - no wrap needed) ===")
    top = face_by_normal(pad.Shape, App.Vector(0, 0, 1))
    log("target face:", top)
    active = push_pull_via_gui(doc, pad, top, 4.0)
    log("IsActive() before invoking:", active)
    pp1 = doc.getObject("PushPull")
    log("pp1:", pp1.Name, pp1.TypeId, "valid:", pp1.Shape.isValid(), "vol:", pp1.Shape.Volume, "(expect 2400 = 20*10*12)")
    log("pp1 BaseFeature:", pp1.BaseFeature.Name, "(expect Pad - chained straight on, no auto-wrap Body needed)")
    log("body.Tip:", body.Tip.Name, "(expect PushPull)")
    log("pad.ViewObject.Visibility:", pad.ViewObject.Visibility, "(expect False, no longer Tip)")

    log("\n=== op 2: pull (cut) one side face inward, like notching a bracket ===")
    side = face_by_normal(pp1.Shape, App.Vector(1, 0, 0))
    log("target face:", side)
    push_pull_via_gui(doc, pp1, side, -3.0)
    pp2 = doc.getObject("PushPull001")
    log("pp2:", pp2.Name, "valid:", pp2.Shape.isValid(), "vol:", pp2.Shape.Volume, "(expect 2040 = 17*10*12)")
    log("body.Tip:", body.Tip.Name, "(expect PushPull001)")

    log("\n=== op 3: push the opposite-axis side face outward ===")
    side2 = face_by_normal(pp2.Shape, App.Vector(0, 1, 0))
    log("target face:", side2)
    push_pull_via_gui(doc, pp2, side2, 2.0)
    pp3 = doc.getObject("PushPull002")
    log("pp3:", pp3.Name, "valid:", pp3.Shape.isValid(), "vol:", pp3.Shape.Volume, "(expect 2448 = 17*12*12)")
    log("body.Tip:", body.Tip.Name, "(expect PushPull002)")
    log("Face count on final shape:", len(pp3.Shape.Faces), "(expect 6 if removeSplitter kept it clean)")

    log("\n=== visibility sanity across the whole chain ===")
    for name in ["Pad", "PushPull", "PushPull001", "PushPull002"]:
        o = doc.getObject(name)
        log(f"  {name}.Visibility:", o.ViewObject.Visibility)

    Gui.SendMsgToActiveView("ViewFit")
    Gui.updateGui()
    time.sleep(1)
    img = os.path.join(SCRATCH, "dogfood_bracket.png")
    Gui.ActiveDocument.ActiveView.saveImage(img, 1200, 800, "White")
    log("\nSaved screenshot:", img)
    log("Done.")
except Exception:
    log(traceback.format_exc())
finally:
    out.close()
    os._exit(0)
