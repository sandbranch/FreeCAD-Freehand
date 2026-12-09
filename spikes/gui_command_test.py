"""CI-suitable regression test for freehand/commands.py (PushPullFaceCommand),
the actual GUI command wiring, not just the feature.py mechanic that
test_feature_headless.py covers headlessly: IsActive()'s selection-based
enable/disable logic, and Activated() opening the task panel, cancelled and
confirmed through the panel's real buttons. The panel itself (live preview,
errors, undo, re-editing) is covered in depth by gui_taskpanel_test.py.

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
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import FreeCAD as App
import FreeCADGui as Gui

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
    # Load InitGui.py the way FreeCAD loads an add-on from Mod/: no
    # __file__, and separate globals and locals (a plain import hides both;
    # each broke startup loading on 26.3, see CLAUDE.md "Installed").
    _init = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "InitGui.py")
    _g = {"__name__": "__main__", "__builtins__": __builtins__}
    exec(compile(open(_init).read(), _init, "exec"), _g, {})
    log("InitGui.py loaded like FreeCAD does; workbench registered:",
        "FreehandWorkbench" in Gui.listWorkbenches())
    assert "FreehandWorkbench" in Gui.listWorkbenches()
    Gui.activateWorkbench("FreehandWorkbench")
    import panel_driver as pd

    doc = App.newDocument("CiGuiCommandTest")
    box = doc.addObject("Part::Box", "Box")
    box.Length = 10
    box.Width = 10
    box.Height = 10
    doc.recompute()
    box = pd.as_shape(box)   # the Body path; primitives: gui_primitive_test.py
    Gui.ActiveDocument = Gui.getDocument(doc.Name)
    ORANGE = (0.95, 0.65, 0.3, 1.0)
    box.ViewObject.ShapeColor = ORANGE

    def colour(obj):
        c = obj.ViewObject.ShapeColor
        return tuple(round(x, 3) for x in c[:3])

    log("\n=== IsActive(): no selection starts the drag mode, so it is enabled ===")
    Gui.Selection.clearSelection()
    active = Gui.isCommandActive("Freehand_PushPull")
    log("IsActive():", active, "(expect True; the mode itself is in gui_drag_test.py)")
    assert active is True

    log("\n=== IsActive(): an EDGE selected, not a face ===")
    Gui.Selection.addSelection(doc.Name, box.Name, "Edge1")
    active = Gui.isCommandActive("Freehand_PushPull")
    log("IsActive():", active, "(expect False)")
    assert active is False

    log("\n=== IsActive(): a planar face selected ===")
    Gui.Selection.clearSelection()
    face = top_face_name(box.Shape)
    Gui.Selection.addSelection(doc.Name, box.Name, face)
    active = Gui.isCommandActive("Freehand_PushPull")
    log("IsActive():", active, "(expect True)")
    assert active is True

    log("\n=== Activated(): task panel CANCELLED: no object should be left ===")
    before_objs = set(o.Name for o in doc.Objects)
    Gui.runCommand("Freehand_PushPull")
    assert pd.active_panel() is not None, "the command should open the task panel"
    pd.press_cancel()
    after_objs = set(o.Name for o in doc.Objects)
    log("objects before:", before_objs)
    log("objects after cancel:", after_objs, "(expect unchanged)")
    assert after_objs == before_objs

    log("\n=== Activated(): task panel CONFIRMED: real push-pull via the real command ===")
    Gui.Selection.clearSelection()
    Gui.Selection.addSelection(doc.Name, box.Name, face)
    Gui.runCommand("Freehand_PushPull")
    pd.type_distance(5.0)
    pd.press_ok()
    assert pd.active_panel() is None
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

    log("\n=== The wrapped solid keeps its colour (Body, base feature, PushPull) ===")
    body = pp.getParentGeoFeatureGroup()
    want = tuple(round(x, 3) for x in ORANGE[:3])
    log("source", colour(box), "Body", colour(body), "BaseFeature", colour(body.Group[0]),
        "PushPull", colour(pp))
    assert colour(body) == want and colour(body.Group[0]) == want and colour(pp) == want
    assert box.ViewObject.Visibility is False

    log("\n=== IsActive(): re-check after the first op, chaining a second push-pull ===")
    Gui.Selection.clearSelection()
    face2 = top_face_name(pp_shape)
    Gui.Selection.addSelection(doc.Name, pp.Name, face2)
    active = Gui.isCommandActive("Freehand_PushPull")
    log("IsActive() on the new Tip's face:", active, "(expect True)")
    assert active is True

    Gui.runCommand("Freehand_PushPull")
    pd.type_distance(-3.0)
    pd.press_ok()
    assert pd.active_panel() is None
    doc.recompute()
    pp2 = doc.getObject("PushPull001")
    assert pp2 is not None
    pp2_shape = pp2.Shape
    log("pp2:", pp2.Name, "vol:", pp2_shape.Volume, "(expect 1200 = 10*10*12, i.e. height 10+5-3=12)")
    assert abs(pp2_shape.Volume - 1200) < 1e-6
    assert pp2.getParentGeoFeatureGroup() is pp.getParentGeoFeatureGroup(), "should reuse the same Body"
    log("pp2 colour", colour(pp2), "(expect the colour of the feature it builds on)")
    assert colour(pp2) == want

    log("\nAll assertions passed.")
except Exception:
    log(traceback.format_exc())
finally:
    out.close()
    os._exit(0)
