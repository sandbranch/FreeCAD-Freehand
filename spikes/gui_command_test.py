"""CI-suitable regression test for pushpull/commands.py (PushPullFaceCommand) -
the actual GUI command wiring, not just the feature.py mechanic that
test_feature_headless.py already covers headlessly. Nothing before this
exercised IsActive()'s selection-based enable/disable logic or Activated()'s
dialog-cancel early-return path in an assertable, repeatable way - both were
only ever checked manually via the gui_verify_*/dogfood_* scripts, by eye.

Deliberately does NOT exercise the over-deep-pull error path (the
QtGui.QMessageBox.warning(...) in Activated()'s except ValueError branch) -
that's a real modal dialog that would hang forever with no user to click it
under a virtual/offscreen display with no window manager. Worth testing
separately (e.g. by monkeypatching QMessageBox too) but out of scope here.

Needs a real GUI-mode FreeCAD process (not freecadcmd - FreeCADGui/PySide
aren't available there), run under a real or virtual (Xvfb) X display.

Run with: <freecad-gui-binary> spikes/gui_command_test.py
(e.g. squashfs-root/usr/bin/freecad after --appimage-extract, or
flatpak run org.freecad.FreeCAD, or xvfb-run -a <freecad-gui-binary> ...)
"""
import os
import sys
import traceback

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import FreeCAD as App
import FreeCADGui as Gui
from PySide import QtGui

SCRATCH = os.path.dirname(os.path.abspath(__file__))
out = open(os.path.join(SCRATCH, "gui_command_test_out.txt"), "w")


def log(*a):
    out.write(" ".join(str(x) for x in a) + "\n")
    out.flush()


def top_face_name(shape):
    for i, f in enumerate(shape.Faces):
        if f.normalAt(0, 0).z > 0.99:
            return f"Face{i + 1}"
    return None


try:
    log("GuiUp:", App.GuiUp)
    import InitGui  # noqa: F401
    Gui.activateWorkbench("PushPullWorkbench")

    doc = App.newDocument("CiGuiCommandTest")
    box = doc.addObject("Part::Box", "Box")
    box.Length = 10
    box.Width = 10
    box.Height = 10
    doc.recompute()
    Gui.ActiveDocument = Gui.getDocument(doc.Name)

    log("\n=== IsActive(): no selection ===")
    Gui.Selection.clearSelection()
    active = Gui.isCommandActive("PushPull_PushPullFace")
    log("IsActive():", active, "(expect False)")
    assert active is False

    log("\n=== IsActive(): an EDGE selected, not a face ===")
    Gui.Selection.addSelection(doc.Name, box.Name, "Edge1")
    active = Gui.isCommandActive("PushPull_PushPullFace")
    log("IsActive():", active, "(expect False)")
    assert active is False

    log("\n=== IsActive(): a planar face selected ===")
    Gui.Selection.clearSelection()
    face = top_face_name(box.Shape)
    Gui.Selection.addSelection(doc.Name, box.Name, face)
    active = Gui.isCommandActive("PushPull_PushPullFace")
    log("IsActive():", active, "(expect True)")
    assert active is True

    log("\n=== Activated(): dialog CANCELLED (ok=False) - no object should be created ===")
    before_objs = set(o.Name for o in doc.Objects)
    QtGui.QInputDialog.getDouble = staticmethod(lambda *a, **k: (5.0, False))
    Gui.runCommand("PushPull_PushPullFace")
    after_objs = set(o.Name for o in doc.Objects)
    log("objects before:", before_objs)
    log("objects after cancel:", after_objs, "(expect unchanged)")
    assert after_objs == before_objs

    log("\n=== Activated(): dialog CONFIRMED - real push-pull via the real command ===")
    QtGui.QInputDialog.getDouble = staticmethod(lambda *a, **k: (5.0, True))
    Gui.runCommand("PushPull_PushPullFace")
    doc.recompute()
    pp = doc.getObject("PushPull")
    assert pp is not None
    # Capture .Shape once into a local rather than re-accessing obj.Shape
    # repeatedly inside a single chained/ternary expression - empirically
    # confirmed (see CLAUDE.md "CI" section) that the latter can observe a
    # stale/inconsistent value under this offscreen GUI execution mode, even
    # though isolated single accesses are always correct.
    pp_shape = pp.Shape
    log("pp:", pp.Name, "valid:", pp_shape.isValid(), "vol:", pp_shape.Volume, "(expect 1500)")
    assert pp_shape.isValid()
    assert abs(pp_shape.Volume - 1500) < 1e-6
    assert pp.TypeId == "PartDesign::FeaturePython"

    log("\n=== IsActive(): re-check after the first op, chaining a second push-pull ===")
    Gui.Selection.clearSelection()
    face2 = top_face_name(pp_shape)
    Gui.Selection.addSelection(doc.Name, pp.Name, face2)
    active = Gui.isCommandActive("PushPull_PushPullFace")
    log("IsActive() on the new Tip's face:", active, "(expect True)")
    assert active is True

    QtGui.QInputDialog.getDouble = staticmethod(lambda *a, **k: (-3.0, True))
    Gui.runCommand("PushPull_PushPullFace")
    doc.recompute()
    pp2 = doc.getObject("PushPull001")
    assert pp2 is not None
    pp2_shape = pp2.Shape
    log("pp2:", pp2.Name, "vol:", pp2_shape.Volume, "(expect 1200 = 10*10*12, i.e. height 10+5-3=12)")
    assert abs(pp2_shape.Volume - 1200) < 1e-6
    assert pp2.getParentGeoFeatureGroup() is pp.getParentGeoFeatureGroup(), "should reuse the same Body"

    log("\nAll assertions passed.")
except Exception:
    log(traceback.format_exc())
finally:
    out.close()
    os._exit(0)
