"""GUI regression test for the Push/Pull task panel (freehand/taskpanel.py):
live preview, error display without a modal dialog, OK/Cancel through the
real task-view buttons, one undo step per create or edit, and re-editing
by double-click.

Run with: <freecad-gui-binary> spikes/gui_taskpanel_test.py
Locally on the flatpak, use a fresh user profile (an add-on in the everyday
profile blocks offscreen startup; see CLAUDE.md "Task panel"):
  mkdir -p ~/.cache/freehand-test-home && flatpak run \
      --env=QT_QPA_PLATFORM=offscreen \
      --env=FREECAD_USER_HOME=$HOME/.cache/freehand-test-home \
      org.freecad.FreeCAD $PWD/spikes/gui_taskpanel_test.py
In CI: QT_QPA_PLATFORM=offscreen squashfs-root/usr/bin/freecad spikes/gui_taskpanel_test.py
Results go to spikes/gui_taskpanel_test_out.txt, ending in
"All assertions passed." (GUI mode sends print() to the Report view and
exits 0 on exceptions; see CLAUDE.md Spike 4 and "CI").
"""
import os
import sys
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)

import FreeCAD as App
import FreeCADGui as Gui

out = open(os.path.join(HERE, "gui_taskpanel_test_out.txt"), "w")


def log(*a):
    out.write(" ".join(str(x) for x in a) + "\n")
    out.flush()


def top_face(obj):
    shape = obj.Shape
    for i, f in enumerate(shape.Faces):
        if f.normalAt(0, 0).z > 0.99:
            return f"Face{i + 1}"
    raise AssertionError("no top face")


def vol(obj):
    shape = obj.Shape  # read once, see CLAUDE.md "CI" (offscreen quirk)
    return shape.Volume


def close(a, b):
    return abs(a - b) < 1e-6


try:
    import InitGui  # noqa: F401
    Gui.activateWorkbench("FreehandWorkbench")
    from freehand.taskpanel import active_panel
    import panel_driver as pd

    doc = App.newDocument("TaskPanelTest")
    Gui.ActiveDocument = Gui.getDocument(doc.Name)
    box = doc.addObject("Part::Box", "Box")
    box.Length = box.Width = box.Height = 10
    doc.recompute()
    doc.UndoMode = 1
    base_objects = set(o.Name for o in doc.Objects)
    undo_before = doc.UndoCount

    log("=== Cancel on a new Push/Pull leaves the document as it was ===")
    Gui.Selection.addSelection(doc.Name, box.Name, top_face(box))
    Gui.runCommand("Freehand_PushPull")
    assert active_panel() is not None, "the command should open the task panel"
    assert Gui.Control.activeDialog()
    pp = doc.getObject("PushPull")
    log("opened with distance", pp.Distance.Value, "vol", vol(pp))
    assert close(pp.Distance.Value, 5.0) and close(vol(pp), 1500)
    assert box.ViewObject.Visibility is False, "wrapped source should be hidden while editing"
    log("IsActive while the panel is open:", Gui.isCommandActive("Freehand_PushPull"))
    assert Gui.isCommandActive("Freehand_PushPull") is False
    pd.press_cancel()
    after = set(o.Name for o in doc.Objects)
    log("objects after cancel:", sorted(after), "expected", sorted(base_objects))
    assert after == base_objects, "Cancel must remove the feature and the wrapper Body"
    assert active_panel() is None and not Gui.Control.activeDialog()
    assert box.ViewObject.Visibility is True, "Cancel must show the source solid again"
    assert doc.UndoCount == undo_before, "Cancel must not leave an undo step"
    assert close(vol(box), 1000)

    log("\n=== Live preview, errors in the panel, OK ===")
    Gui.Selection.clearSelection()
    Gui.Selection.addSelection(doc.Name, box.Name, top_face(box))
    Gui.runCommand("Freehand_PushPull")
    pp = doc.getObject("PushPull")
    pd.type_distance(8)
    log("typed 8: Distance", pp.Distance.Value, "vol", vol(pp))
    assert close(pp.Distance.Value, 8) and close(vol(pp), 1800), "preview should follow the spin box"
    pd.type_text("0.25 in")
    log("typed '0.25 in': Distance", pp.Distance.Value, "vol", vol(pp))
    assert close(pp.Distance.Value, 6.35) and close(vol(pp), 1635), "units should be parsed"
    pd.type_text("2*3 mm")
    log("typed '2*3 mm': Distance", pp.Distance.Value)
    assert close(pp.Distance.Value, 6), "arithmetic should be parsed"
    pd.type_distance(-4)
    log("typed -4: vol", vol(pp))
    assert close(vol(pp), 600)

    pd.type_distance(0)
    err = pd.panel().error_text()
    log("typed 0: error text:", repr(err), "status label:", repr(pd.panel().status.text()))
    assert err and pd.panel().status.text() == err
    pd.press_ok()
    assert active_panel() is not None, "OK must be refused while the distance is zero"

    pd.type_distance(-15)
    err = pd.panel().error_text()
    log("typed -15 (deeper than the box): error text:", repr(err))
    assert err, "an over-deep pull must show an error, not a modal box"
    pd.press_ok()
    assert active_panel() is not None, "OK must be refused while the feature is invalid"

    pd.type_distance(3)
    assert pd.panel().error_text() == "" and pd.panel().status.text() == ""
    pd.press_ok()
    log("after OK: panel open?", active_panel() is not None, "vol", vol(pp))
    assert active_panel() is None and not Gui.Control.activeDialog()
    assert close(vol(pp), 1300)
    body = pp.getParentGeoFeatureGroup()
    assert body.Tip is pp
    assert pp.ViewObject.Visibility is True and box.ViewObject.Visibility is False
    log("undo names:", doc.UndoNames)
    assert doc.UndoCount == undo_before + 1, "create must be exactly one undo step"
    assert doc.UndoNames[0] == "Push/Pull"

    log("\n=== One Undo removes the whole create, Redo brings it back ===")
    doc.undo()
    doc.recompute()
    after = set(o.Name for o in doc.Objects)
    log("after undo:", sorted(after), "box visible:", box.ViewObject.Visibility)
    assert after == base_objects
    assert box.ViewObject.Visibility is True
    doc.redo()
    doc.recompute()
    pp = doc.getObject("PushPull")
    log("after redo: vol", vol(pp))
    assert pp is not None and close(vol(pp), 1300)

    log("\n=== Double-click reopens the panel; Cancel restores the distance ===")
    undo_before_edit = doc.UndoCount
    assert pp.ViewObject.Proxy.doubleClicked(pp.ViewObject) is True
    assert active_panel() is not None and active_panel().is_new is False
    shown = pd.panel().distance.property("rawValue")
    log("panel shows", shown)
    assert close(shown, 3)
    pd.type_distance(6)
    assert close(vol(pp), 1600)
    pd.press_cancel()
    log("after cancel: Distance", pp.Distance.Value, "vol", vol(pp))
    assert close(pp.Distance.Value, 3) and close(vol(pp), 1300)
    assert doc.getObject("PushPull") is pp, "cancelling an edit must not delete the feature"
    assert doc.UndoCount == undo_before_edit

    log("\n=== Edit + OK is one undo step ===")
    pp.ViewObject.Proxy.doubleClicked(pp.ViewObject)
    pd.type_distance(6)
    pd.press_ok()
    assert close(vol(pp), 1600)
    log("undo names:", doc.UndoNames)
    assert doc.UndoCount == undo_before_edit + 1
    assert doc.UndoNames[0] == "Edit Push/Pull"
    doc.undo()
    doc.recompute()
    log("after undo: Distance", pp.Distance.Value, "vol", vol(pp))
    assert close(pp.Distance.Value, 3) and close(vol(pp), 1300)

    log("\n=== Chaining a second Push/Pull through the panel ===")
    pd.push_pull(doc.Name, pp.Name, top_face(pp), 2)
    pp2 = doc.getObject("PushPull001")
    assert pp2 is not None and close(vol(pp2), 1500)
    assert pp2.getParentGeoFeatureGroup() is body and body.Tip is pp2

    log("\nAll assertions passed.")
except Exception:
    log(traceback.format_exc())
finally:
    out.close()
    os._exit(0)
