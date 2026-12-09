"""GUI regression test for the Push/Pull task panel (freehand/taskpanel.py):
live preview, error display without a modal dialog, OK/Cancel through the
real task-view buttons, one undo step per create or edit, re-editing by
double-click, and Up to (click a vertex, edge or parallel face to make the
face flush with it), including through a rotated Body placement, and snap
to grid (stepping lands on grid lines, typed values and picks stay exact).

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
    from freehand.placement import global_placement
    import panel_driver as pd

    doc = App.newDocument("TaskPanelTest")
    Gui.ActiveDocument = Gui.getDocument(doc.Name)
    box = doc.addObject("Part::Box", "Box")
    box.Length = box.Width = box.Height = 10
    doc.recompute()
    box = pd.as_shape(box)   # the Body path; primitives: gui_primitive_test.py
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

    log("\n=== Up to: pick a vertex, edge or face to push flush with it ===")
    doc2 = App.newDocument("UpToTest")
    Gui.ActiveDocument = Gui.getDocument(doc2.Name)
    a = doc2.addObject("Part::Box", "A")
    a.Length = a.Width = a.Height = 10
    b = doc2.addObject("Part::Box", "B")  # spans z 3..28, beside A
    b.Length = b.Width = 10
    b.Height = 25
    b.Placement = App.Placement(App.Vector(20, 0, 3), App.Rotation())
    doc2.recompute()
    a = pd.as_shape(a)

    def face_where(obj, pred):
        for i, f in enumerate(obj.Shape.Faces):
            if pred(f):
                return f"Face{i + 1}"
        raise AssertionError("no such face")

    def edge_where(obj, pred):
        for i, e in enumerate(obj.Shape.Edges):
            if pred(e):
                return f"Edge{i + 1}"
        raise AssertionError("no such edge")

    def vertex_where(obj, pred):
        for i, v in enumerate(obj.Shape.Vertexes):
            if pred(v.Point):
                return f"Vertex{i + 1}"
        raise AssertionError("no such vertex")

    Gui.Selection.clearSelection()
    Gui.Selection.addSelection(doc2.Name, a.Name, top_face(a))
    Gui.runCommand("Freehand_PushPull")
    pp = doc2.getObject("PushPull")
    p = pd.panel()

    pd.pick(doc2.Name, b.Name, face_where(b, lambda f: f.normalAt(0, 0).z > 0.99))
    log("picked B's top face: Distance", pp.Distance.Value, "info:", p.pick_info.text())
    assert close(pp.Distance.Value, 18) and close(vol(pp), 2800)
    assert "B.Face" in p.pick_info.text()
    assert not Gui.Selection.getSelectionEx(), "a pick should not stay selected"

    pd.pick(doc2.Name, b.Name, edge_where(
        b, lambda e: all(abs(v.Point.z - 3) < 1e-9 for v in e.Vertexes)))
    log("picked a bottom edge of B: Distance", pp.Distance.Value)
    assert close(pp.Distance.Value, -7) and close(vol(pp), 300)

    pd.pick(doc2.Name, b.Name, vertex_where(b, lambda q: abs(q.z - 28) < 1e-9))
    log("picked a top vertex of B: Distance", pp.Distance.Value)
    assert close(pp.Distance.Value, 18)

    pd.pick(doc2.Name, b.Name, face_where(b, lambda f: abs(f.normalAt(0, 0).x) > 0.99))
    log("picked B's side face:", repr(p.pick_info.text()), "Distance", pp.Distance.Value)
    assert "not parallel" in p.pick_info.text() and close(pp.Distance.Value, 18)

    pd.pick(doc2.Name, b.Name, edge_where(
        b, lambda e: abs(e.Vertexes[0].Point.z - e.Vertexes[1].Point.z) > 1))
    log("picked a vertical edge:", repr(p.pick_info.text()))
    assert "not parallel" in p.pick_info.text() and close(pp.Distance.Value, 18)

    # A pick on the push-pull's own preview, through the Body path a real
    # click produces: its bottom face is the original z=0 plane, 10 below
    # the target face's original plane.
    body = pp.getParentGeoFeatureGroup()
    pd.pick(doc2.Name, body.Name, pp.Name + "." +
            face_where(pp, lambda f: f.normalAt(0, 0).z < -0.99))
    log("picked own bottom face via Body path: Distance", pp.Distance.Value,
        "info:", p.pick_info.text())
    assert close(pp.Distance.Value, -10)
    assert "PushPull.Face" in p.pick_info.text()
    # A non-round flush height must stay exact through OK: the spin box
    # rounds to its displayed decimals (2.236 became 2.24), so the pick is
    # applied to the feature directly and OK does not re-apply the box.
    m = doc2.addObject("Part::Vertex", "Mark")
    m.X, m.Y, m.Z = 40, 0, 13.4567891
    doc2.recompute()
    pd.pick(doc2.Name, m.Name, "Vertex1")
    log("picked a vertex at z=13.4567891: Distance", repr(pp.Distance.Value),
        "box shows", pd.panel().distance.property("rawValue"))
    assert abs(pp.Distance.Value - 3.4567891) < 1e-9
    pd.press_ok()
    log("after OK: Distance", repr(pp.Distance.Value))
    assert active_panel() is None and abs(pp.Distance.Value - 3.4567891) < 1e-9
    pp.ViewObject.Proxy.doubleClicked(pp.ViewObject)
    pd.type_distance(18)
    pd.press_ok()
    assert active_panel() is None and close(vol(pp), 2800)

    log("\n=== Up to through a rotated, placed solid (global coordinates) ===")
    d = doc2.addObject("Part::Box", "D")  # rotated so its local +z faces global -y
    d.Length = d.Width = d.Height = 10
    d.Placement = App.Placement(App.Vector(0, 40, 5), App.Rotation(App.Vector(1, 0, 0), 90))
    doc2.recompute()
    d = pd.as_shape(d)
    d_face = face_where(d, lambda f: f.normalAt(0, 0).y < -0.99)
    d_y = d.Shape.getElement(d_face).Vertexes[0].Point.y
    log("D's -y face sits at y =", d_y)
    assert close(d_y, 30)
    Gui.Selection.clearSelection()
    Gui.Selection.addSelection(doc2.Name, d.Name, d_face)
    Gui.runCommand("Freehand_PushPull")
    ppd = doc2.getObject("PushPull001")
    pd.pick(doc2.Name, b.Name, vertex_where(b, lambda q: abs(q.y) < 1e-9))
    log("picked a vertex of B at y=0: Distance", ppd.Distance.Value, "(expect 30)")
    assert close(ppd.Distance.Value, 30) and close(vol(ppd), 4000)
    pd.press_ok()
    bd = ppd.getParentGeoFeatureGroup()
    gl = [global_placement(bd).multVec(v.Point).y for v in ppd.Shape.Vertexes]
    log("global y range of the result:", min(gl), max(gl), "(expect 0 .. 40)")
    assert close(min(gl), 0) and close(max(gl), 40)

    log("\n=== Snap to grid ===")
    from PySide import QtCore
    from freehand import taskpanel
    prefs = App.ParamGet(taskpanel.PREFS)
    draft = App.ParamGet("User parameter:BaseApp/Preferences/Mod/Draft")
    prefs.RemString("GridStep")
    prefs.SetBool("SnapToGrid", False)
    draft.SetString("gridSpacing", "2.5 mm")
    log("default step from Draft's gridSpacing:", taskpanel.default_grid_step())
    assert close(taskpanel.default_grid_step(), 2.5)

    doc3 = App.newDocument("GridTest")
    Gui.ActiveDocument = Gui.getDocument(doc3.Name)
    g = doc3.addObject("Part::Box", "G")
    g.Length = g.Width = g.Height = 10
    doc3.recompute()
    g = pd.as_shape(g)
    Gui.Selection.clearSelection()
    Gui.Selection.addSelection(doc3.Name, g.Name, top_face(g))
    Gui.runCommand("Freehand_PushPull")
    pp = doc3.getObject("PushPull")
    p = pd.panel()
    assert not p.snap.isChecked() and close(p.grid_step(), 2.5)

    pd.type_distance(7.3)
    pd.press_key(QtCore.Qt.Key_Up)
    log("snap off, Up from 7.3:", pp.Distance.Value, "(expect 8.3)")
    assert close(pp.Distance.Value, 8.3)

    p.snap.setChecked(True)
    p.grid.setProperty("rawValue", 5.0)
    pd.type_distance(7.3)
    log("snap on, typed 7.3 stays:", pp.Distance.Value)
    assert close(pp.Distance.Value, 7.3)
    pd.press_key(QtCore.Qt.Key_Up)
    log("Up from 7.3 on a 5 mm grid:", pp.Distance.Value, "(expect 10)")
    assert close(pp.Distance.Value, 10) and close(vol(pp), 2000)
    pd.press_key(QtCore.Qt.Key_Down)
    log("Down:", pp.Distance.Value, "(expect 5)")
    assert close(pp.Distance.Value, 5)
    pd.type_distance(7.3)
    pd.press_key(QtCore.Qt.Key_Down)
    log("Down from 7.3:", pp.Distance.Value, "(expect 5)")
    assert close(pp.Distance.Value, 5)
    pd.press_key(QtCore.Qt.Key_PageUp)
    log("Page Up from 5:", pp.Distance.Value, "(expect 55, ten grid lines)")
    assert close(pp.Distance.Value, 55)
    pd.type_distance(7.3)
    pd.wheel(1)
    log("wheel up from 7.3:", pp.Distance.Value, "(expect 10)")
    assert close(pp.Distance.Value, 10)
    pd.wheel(-1)
    log("wheel down:", pp.Distance.Value, "(expect 5)")
    assert close(pp.Distance.Value, 5)
    pd.type_distance(-2.2)
    pd.click_up_arrow()
    log("up arrow clicked from -2.2:", pp.Distance.Value, "(expect 0, then an error)")
    assert close(pp.Distance.Value, 0) and pd.panel().error_text()
    pd.click_up_arrow()
    log("up arrow again:", pp.Distance.Value, "(expect 5)")
    assert close(pp.Distance.Value, 5)
    pd.type_text("12.3 mm")
    log("typed 12.3 stays:", pp.Distance.Value)
    assert close(pp.Distance.Value, 12.3)

    log("saved prefs:", prefs.GetBool("SnapToGrid", False), prefs.GetString("GridStep", ""))
    assert prefs.GetBool("SnapToGrid", False) is True and prefs.GetString("GridStep", "") == "5 mm"
    pd.press_ok()
    assert close(vol(pp), 2230)

    Gui.Selection.clearSelection()
    Gui.Selection.addSelection(doc3.Name, pp.getParentGeoFeatureGroup().Name,
                               pp.Name + "." + top_face(pp))
    Gui.runCommand("Freehand_PushPull")
    p = pd.panel()
    log("a new panel remembers: snap", p.snap.isChecked(), "step", p.grid_step())
    assert p.snap.isChecked() and close(p.grid_step(), 5)
    pd.press_cancel()
    prefs.SetBool("SnapToGrid", False)

    log("\nAll assertions passed.")
except Exception:
    log(traceback.format_exc())
finally:
    out.close()
    os._exit(0)
