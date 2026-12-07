"""GUI-mode verification for CLAUDE.md Spike 4 step 3/4: run inside a real
FreeCAD GUI process (no OS-level mouse/keyboard automation available in this
environment, so this drives the same GUI APIs a real click would - real
Selection, real Gui.runCommand(), real ViewObject/auto-visibility - just
without a physical mouse). Mirrors the two-pass verification pattern used
for the workbench shell (headless + GUI).

Run with: flatpak run org.freecad.FreeCAD spikes/gui_verify_body_wrap.py
"""
import os
import sys
import time
import traceback

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import FreeCAD as App
import FreeCADGui as Gui
from PySide import QtGui

# FreeCAD GUI mode redirects print() to the Report View panel, not this
# process's stdout - write results to a file instead so they're actually
# retrievable, and force-exit at the end instead of falling into the GUI
# event loop (this script drives verification, not interactive use).
out = open(os.path.join(ROOT, "spikes", "gui_verify_out.txt"), "w")


def log(*a):
    out.write(" ".join(str(x) for x in a) + "\n")
    out.flush()


try:
    log("GuiUp:", App.GuiUp)

    import InitGui  # noqa: F401 - registers FreehandWorkbench
    Gui.activateWorkbench("FreehandWorkbench")
    log("Active workbench:", Gui.activeWorkbench().name())

    doc = App.newDocument("GuiVerify")
    box = doc.addObject("Part::Box", "Box")
    box.Length = 10
    box.Width = 10
    box.Height = 10
    doc.recompute()
    box.ViewObject.Visibility = True
    Gui.ActiveDocument = Gui.getDocument(doc.Name)
    Gui.ActiveDocument.ActiveView.viewAxonometric()
    Gui.SendMsgToActiveView("ViewFit")

    top_face_index = None
    for i, f in enumerate(box.Shape.Faces):
        if f.normalAt(0, 0).z > 0.99:
            top_face_index = i + 1
            break
    log("top face index:", top_face_index)

    # Simulate the real selection a user makes by clicking a face in the 3D view.
    Gui.Selection.clearSelection()
    Gui.Selection.addSelection(doc.Name, box.Name, f"Face{top_face_index}")
    sel = Gui.Selection.getSelectionEx()
    log("Selected:", [(s.Object.Name, s.SubElementNames) for s in sel])

    log("IsActive():", Gui.isCommandActive("Freehand_PushPull"))

    # Activated() pops a real QInputDialog - monkeypatch it to supply a
    # distance without needing mouse/keyboard input, same trick used to
    # unblock GUI testing without OS-level automation tools available here.
    _orig_getDouble = QtGui.QInputDialog.getDouble
    QtGui.QInputDialog.getDouble = staticmethod(lambda *a, **k: (5.0, True))
    try:
        Gui.runCommand("Freehand_PushPull")
    finally:
        QtGui.QInputDialog.getDouble = _orig_getDouble

    doc.recompute()

    pp = doc.getObject("PushPull")
    log("\n=== after first push/pull ===")
    log("pp:", pp.Name, pp.TypeId, "Shape valid:", pp.Shape.isValid(), "vol:", pp.Shape.Volume, "(expect 1500)")

    body = pp.getParentGeoFeatureGroup()
    log("Body created:", body.Name if body else None, body.TypeId if body else None)
    log("Body.Tip:", body.Tip.Name, "(expect PushPull)")

    log("\n=== auto-visibility check ===")
    log("box.ViewObject.Visibility:", box.ViewObject.Visibility, "(expect False - wrapped/superseded)")
    log("pp.ViewObject.Visibility:", pp.ViewObject.Visibility, "(expect True - Tip)")
    base_wrapper = [o for o in body.Group if o.Name != "PushPull"]
    for o in base_wrapper:
        log(f"{o.Name}.ViewObject.Visibility:", o.ViewObject.Visibility, "(expect False, not Tip)")
    log("body.ViewObject.Visibility:", body.ViewObject.Visibility, "(expect True)")

    Gui.SendMsgToActiveView("ViewFit")
    Gui.updateGui()
    time.sleep(1)
    img_path = os.path.join(ROOT, "spikes", "gui_verify_screenshot.png")
    Gui.ActiveDocument.ActiveView.saveImage(img_path, 1200, 800, "White")
    log("Saved screenshot:", img_path)

    log("\n=== second chained push/pull, via GUI command again ===")
    top_face_index2 = None
    for i, f in enumerate(pp.Shape.Faces):
        if f.normalAt(0, 0).z > 0.99:
            top_face_index2 = i + 1
            break
    log("pp's current top face index:", top_face_index2)

    Gui.Selection.clearSelection()
    Gui.Selection.addSelection(doc.Name, pp.Name, f"Face{top_face_index2}")
    log("IsActive() for second call:", Gui.isCommandActive("Freehand_PushPull"))

    QtGui.QInputDialog.getDouble = staticmethod(lambda *a, **k: (2.0, True))
    try:
        Gui.runCommand("Freehand_PushPull")
    finally:
        QtGui.QInputDialog.getDouble = _orig_getDouble
    doc.recompute()

    pp2 = doc.getObject("PushPull001")
    log("pp2:", pp2.Name, "vol:", pp2.Shape.Volume, "(expect 900)")
    body2 = pp2.getParentGeoFeatureGroup()
    log("Same body reused:", body2.Name == body.Name, body2.Name)
    log("Body.Tip now:", body.Tip.Name, "(expect PushPull001)")
    log("pp.ViewObject.Visibility now:", pp.ViewObject.Visibility, "(expect False, no longer Tip)")
    log("pp2.ViewObject.Visibility:", pp2.ViewObject.Visibility, "(expect True)")

    Gui.SendMsgToActiveView("ViewFit")
    Gui.updateGui()
    time.sleep(1)
    img_path2 = os.path.join(ROOT, "spikes", "gui_verify_screenshot2.png")
    Gui.ActiveDocument.ActiveView.saveImage(img_path2, 1200, 800, "White")
    log("Saved screenshot:", img_path2)

    log("\nDone.")
except Exception:
    log(traceback.format_exc())
finally:
    out.close()
    os._exit(0)
