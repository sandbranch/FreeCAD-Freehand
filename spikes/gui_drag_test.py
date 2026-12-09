"""GUI test for the Push/Pull click-and-drag mode (freehand/tool.py).

Needs a real OpenGL view (picking and projection), so it runs under a
virtual X display, not QT_QPA_PLATFORM=offscreen:
  xvfb-run -a -s "-screen 0 1600x1200x24" env QT_QPA_PLATFORM=xcb \\
      squashfs-root/usr/bin/freecad spikes/gui_drag_test.py
or with the flatpak (fresh profile, see CLAUDE.md "Task panel"):
  xvfb-run -a -s "-screen 0 1600x1200x24" flatpak run --socket=x11 \\
      --env=QT_QPA_PLATFORM=xcb --env=FREECAD_USER_HOME=$HOME/.cache/freehand-test-home \\
      org.freecad.FreeCAD $PWD/spikes/gui_drag_test.py

Drags are driven two ways: through the tool's mouse_down/move/up with
viewport positions projected from known 3D points (exact expectations),
and through real Qt mouse events sent to the 3D view, which go through
Quarter and Coin into the tool's event callbacks (the wiring a user's
mouse uses). Results go to spikes/gui_drag_test_out.txt, ending in
"All assertions passed."
"""
import math
import os
import sys
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)

import FreeCAD as App
import FreeCADGui as Gui
import Part

V = App.Vector
out = open(os.path.join(HERE, "gui_drag_test_out.txt"), "w")


def log(*a):
    out.write(" ".join(str(x) for x in a) + "\n")
    out.flush()


def pump(n=10):
    from PySide import QtGui
    for _ in range(n):
        QtGui.QApplication.processEvents()


def vol(obj):
    shape = obj.Shape
    return shape.Volume


try:
    import InitGui  # noqa: F401
    Gui.activateWorkbench("FreehandWorkbench")
    import panel_driver as pd  # noqa: F401  (Qt warning filter, see there)
    from PySide import QtCore, QtGui
    from pivy import coin  # noqa: F401  (getCameraNode needs it loaded)
    from freehand import distancebox
    from freehand.tool import active_tool
    distancebox.save_grid(False, 1.0)

    mw = Gui.getMainWindow()
    mw.move(0, 0)
    mw.resize(1400, 1000)  # inside the 1600x1200 virtual screen
    mw.show()
    pump()
    doc = App.newDocument("DragTest")
    Gui.ActiveDocument = Gui.getDocument(doc.Name)
    box = doc.addObject("Part::Box", "Box")
    box.Length = box.Width = box.Height = 10
    cyl = doc.addObject("Part::Cylinder", "Boss")
    cyl.Radius, cyl.Height = 3, 6
    cyl.Placement.Base = V(25, 0, 0)
    doc.recompute()
    view = Gui.ActiveDocument.ActiveView
    view.viewIsometric()
    view.fitAll()
    pump()

    def vp(p):
        return view.getPointOnViewport(p)

    log("=== Nothing selected: the command starts the mode ===")
    Gui.Selection.clearSelection()
    assert Gui.isCommandActive("Freehand_PushPull") is True
    Gui.runCommand("Freehand_PushPull")
    tool = active_tool()
    assert tool is not None and Gui.Control.activeDialog()
    assert Gui.isCommandActive("Freehand_PushPull") is False
    undo0 = doc.UndoCount

    log("\n=== Drag the box's top face up 7 mm ===")
    p, n = V(5, 5, 10), V(0, 0, 1)
    a, b = vp(p), vp(p + n * 7)
    assert tool.mouse_down(a) is True
    tool.mouse_move(((a[0] + b[0]) / 2, (a[1] + b[1]) / 2))
    pump()
    pp = doc.getObject("PushPull")
    log("mid-drag Distance", pp.Distance.Value, "(about 3.5)")
    assert abs(pp.Distance.Value - 3.5) < 0.5
    tool.mouse_move(b)
    tool.mouse_up(b)
    pump()
    log("released: Distance", pp.Distance.Value, "vol", vol(pp), "popup", tool.popup)
    tol = 1.5 / tool.ppm  # one and a half pixels of mouse movement, in mm
    log("pixels per mm", tool.ppm, "tolerance", tol)
    assert abs(pp.Distance.Value - 7) < tol, "pixel rounding only"
    assert tool.popup is None, "a drag must not open the popup"
    assert doc.UndoCount == undo0 + 1 and doc.UndoNames[0] == "Push/Pull"
    assert active_tool() is tool, "the mode stays on for the next face"

    log("\n=== Snap to grid while dragging (5 mm), side face +x ===")
    distancebox.save_grid(True, 5.0)
    p, n = V(10, 5, 5), V(1, 0, 0)
    a, b = vp(p), vp(p + n * 6.6)
    tool.mouse_down(a)
    tool.mouse_move(b)
    tool.mouse_up(b)
    pump()
    pp2 = doc.getObject("PushPull001")
    log("dragged about 6.6, snapped Distance", pp2.Distance.Value)
    assert pp2.Distance.Value == 5.0
    distancebox.save_grid(False, 1.0)

    log("\n=== Esc during a drag cancels it ===")
    names = set(o.Name for o in doc.Objects)
    undo1 = doc.UndoCount
    p = V(15, 5, 5)
    a, b = vp(p), vp(p + V(3, 0, 0))
    tool.mouse_down(a)
    tool.mouse_move(b)
    pump()
    assert doc.getObject("PushPull002") is not None
    tool.escape()
    pump()
    assert set(o.Name for o in doc.Objects) == names and doc.UndoCount == undo1
    assert active_tool() is tool

    log("\n=== Click (no drag): the popup; type 3, Enter ===")
    top = V(5, 2, 17)  # on the pushed top (height 17)
    a = vp(top)
    tool.mouse_down(a)
    tool.mouse_up(a)
    pump()
    pop = tool.popup
    assert pop is not None and pop.isVisible()
    pp3 = doc.getObject("PushPull002")
    log("popup opened; preview Distance", pp3.Distance.Value)
    pd_qtest = pd._qtest()
    pop.distance.selectAll()
    pd_qtest.keyClicks(pop.distance, "3")
    pump()
    log("typed 3: Distance", pp3.Distance.Value)
    assert abs(pp3.Distance.Value - 3) < 1e-9
    pd_qtest.keyClick(pop.distance, QtCore.Qt.Key_Return)
    pump()
    assert tool.popup is None and doc.UndoNames[0] == "Push/Pull"
    log("applied; vol", vol(pp3))

    log("\n=== Click, invalid value, Enter refused; Esc cancels ===")
    names = set(o.Name for o in doc.Objects)
    a = vp(V(5, 2, 20))
    tool.mouse_down(a)
    tool.mouse_up(a)
    pump()
    pop = tool.popup
    pop.distance.selectAll()
    pd_qtest.keyClicks(pop.distance, "-40")
    pd_qtest.keyClick(pop.distance, QtCore.Qt.Key_Return)
    pump()
    log("after Enter on -40: popup open", tool.popup is not None, "error:", repr(pop.error.text()))
    assert tool.popup is pop and pop.error.text()
    pd_qtest.keyClick(pop.distance, QtCore.Qt.Key_Escape)
    pump()
    assert tool.popup is None and set(o.Name for o in doc.Objects) == names

    log("\n=== Drag a round face: the boss grows by the dragged amount ===")
    # Off the seam line (angle 0, which picks as Edge1), on the side the
    # isometric camera sees.
    ang = math.radians(-30)
    n = V(math.cos(ang), math.sin(ang), 0)
    p = V(25, 0, 3) + n * 3
    a, b = vp(p), vp(p + n * 2)
    log("boss pick at", a, "info", view.getObjectInfo((int(a[0]), int(a[1]))))
    log("mouse_down on boss:", tool.mouse_down(a), "panel msg:", tool.panel.info.text())
    tool.mouse_move(b)
    tool.mouse_up(b)
    pump()
    ppc = [o for o in doc.Objects if o.Name.startswith("PushPull")
           and o.getParentGeoFeatureGroup() is not None
           and o.getParentGeoFeatureGroup().BaseFeature is cyl][0]
    r = [f.Surface.Radius for f in ppc.Shape.Faces if isinstance(f.Surface, Part.Cylinder)][0]
    log("boss radius after drag", r, "(about 5)")
    assert abs(r - 5) < 1.5 / tool.ppm

    log("\n=== Real mouse events into the 3D view, per navigation style ===")
    viewers = [w for w in mw.findChildren(QtGui.QWidget)
               if w.metaObject().className() == "Gui::View3DInventorViewer"]
    assert viewers, "no 3D view widget"
    gl = viewers[0].viewport() if hasattr(viewers[0], "viewport") else viewers[0]
    results = {}
    for style in ("Gui::BlenderNavigationStyle", "Gui::CADNavigationStyle",
                  "Gui::GestureNavigationStyle", "Gui::InventorNavigationStyle",
                  "Gui::OpenCascadeNavigationStyle", "Gui::TouchpadNavigationStyle",
                  "Gui::RevitNavigationStyle", "Gui::TinkerCADNavigationStyle",
                  "Gui::SolidWorksNavigationStyle", "Gui::SiemensNXNavigationStyle",
                  "Gui::MayaGestureNavigationStyle", "Gui::OpenSCADNavigationStyle"):
        view.setNavigationType(style)
        pump()
        h = gl.height()
        tip = doc.getObject("Body").Tip
        z = max(vv.Point.z for vv in tip.Shape.Vertexes)
        p = V(5, 2, z)
        a, b = vp(p), vp(p + V(0, 0, 4))
        qa = QtCore.QPoint(int(a[0]), int(h - a[1]))
        qb = QtCore.QPoint(int(b[0]), int(h - b[1]))
        cam_before = view.getCamera()
        node = view.getCameraNode()
        pose_before = (view.getCameraOrientation(), tuple(node.position.getValue().getValue()))
        before = set(o.Name for o in doc.Objects)
        pd_qtest.mousePress(gl, QtCore.Qt.LeftButton, QtCore.Qt.NoModifier, qa)
        for i in range(1, 6):
            q = qa + (qb - qa) * (i / 5)
            ev = QtGui.QMouseEvent(QtCore.QEvent.MouseMove, QtCore.QPointF(q),
                                   QtCore.QPointF(gl.mapToGlobal(q)), QtCore.Qt.NoButton,
                                   QtCore.Qt.LeftButton, QtCore.Qt.NoModifier)
            QtGui.QApplication.sendEvent(gl, ev)
            pump(3)
        pd_qtest.mouseRelease(gl, QtCore.Qt.LeftButton, QtCore.Qt.NoModifier, qb)
        pump()
        new = [doc.getObject(nm) for nm in set(o.Name for o in doc.Objects) - before]
        new_pp = [o for o in new if o.Name.startswith("PushPull")]
        d = new_pp[0].Distance.Value if len(new_pp) == 1 else None
        pose = (view.getCameraOrientation(), tuple(node.position.getValue().getValue()))
        # Compare pose only: the camera record also holds clipping distances,
        # which change whenever the model grows.
        moved = not (pose[0].isSame(pose_before[0], 1e-9) and
                     max(abs(x - y) for x, y in zip(pose[1], pose_before[1])) < 1e-6)
        selected = [(x.ObjectName, x.SubElementNames) for x in Gui.Selection.getSelectionEx("", 0)]
        results[style] = (d, moved, selected)
        log(f"{style:36s} distance {d} camera moved {moved} selection {selected}")
        if moved:
            view.setCamera(cam_before)
            pump()
        if tool.popup is not None:
            tool.popup.finish(apply=False)
        Gui.Selection.clearSelection()
    ok = {s_: r for s_, r in results.items()
          if r[0] is not None and abs(r[0] - 4) < 2.5 / tool.ppm and not r[1] and not r[2]}
    log("styles where a real drag works cleanly:", sorted(ok))
    assert sorted(ok) == sorted(results), "every navigation style must work"
    view.setNavigationType("Gui::BlenderNavigationStyle")
    pump()

    def real_drag(button, qa, qb, steps=8):
        pd_qtest.mousePress(gl, button, QtCore.Qt.NoModifier, qa)
        for i in range(1, steps + 1):
            q = qa + (qb - qa) * (i / steps)
            ev = QtGui.QMouseEvent(QtCore.QEvent.MouseMove, QtCore.QPointF(q),
                                   QtCore.QPointF(gl.mapToGlobal(q)), QtCore.Qt.NoButton,
                                   button, QtCore.Qt.NoModifier)
            QtGui.QApplication.sendEvent(gl, ev)
            pump(3)
        pd_qtest.mouseRelease(gl, button, QtCore.Qt.NoModifier, qb)
        pump()

    log("\n=== Navigation still works in the mode: middle-drag rotates (Blender) ===")
    rot0 = view.getCameraOrientation()
    names = set(o.Name for o in doc.Objects)
    real_drag(QtCore.Qt.MiddleButton, QtCore.QPoint(200, 200), QtCore.QPoint(320, 260))
    rotated = not view.getCameraOrientation().isSame(rot0, 1e-6)
    log("camera rotated:", rotated, "new objects:", set(o.Name for o in doc.Objects) - names)
    assert rotated and set(o.Name for o in doc.Objects) == names
    view.viewIsometric()
    view.fitAll()
    pump()

    log("\n=== A real click (no drag) opens the popup next to it ===")
    tip = doc.getObject("Body").Tip
    z = max(vv.Point.z for vv in tip.Shape.Vertexes)
    a = vp(V(5, 2, z))
    h = gl.height()
    qa = QtCore.QPoint(int(a[0]), int(h - a[1]))
    assert gl.rect().contains(qa), "the test click must land inside the 3D view"
    pd_qtest.mouseClick(gl, QtCore.Qt.LeftButton, QtCore.Qt.NoModifier, qa)
    pump()
    pop = tool.popup
    assert pop is not None and pop.isVisible()
    click = gl.mapToGlobal(qa)
    area = (QtGui.QApplication.screenAt(click) or QtGui.QApplication.primaryScreen()).availableGeometry()
    geo = pop.frameGeometry()
    log("popup", geo, "click at", click, "screen", area, "mainwindow", mw.frameGeometry(),
        "3D view", gl.width(), gl.height(), "qa", qa)
    assert area.contains(geo), "the popup must be fully on screen"
    assert abs(geo.center().x() - click.x()) < geo.width() + 40
    assert abs(geo.center().y() - click.y()) < geo.height() + 40
    assert not geo.contains(click), "the popup must not cover the clicked point"
    pd_qtest.keyClick(pop.distance, QtCore.Qt.Key_Escape)
    pump()
    assert tool.popup is None

    log("\n=== Esc (a real key press in the 3D view) ends the mode ===")
    pd_qtest.keyClick(view.graphicsView(), QtCore.Qt.Key_Escape)
    pump()
    assert active_tool() is None and not Gui.Control.activeDialog()
    assert Gui.isCommandActive("Freehand_PushPull") is True

    log("\nAll assertions passed.")
except Exception:
    log(traceback.format_exc())
finally:
    out.close()
    os._exit(0)
