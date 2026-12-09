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
    from freehand.distancebox import feature_error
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
    # Not primitives: these test the Body path (primitives: further down).
    box, cyl = pd.as_shape(box), pd.as_shape(cyl)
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

    log("\n=== Dragging the same face again continues that Push/Pull ===")
    names = set(o.Name for o in doc.Objects)
    undo_c = doc.UndoCount
    p = V(5, 5, 10 + pp.Distance.Value)
    d0 = pp.Distance.Value
    a, b = vp(p), vp(p + n * 3)
    assert tool.mouse_down(a) is True
    tool.mouse_move(b)
    tool.mouse_up(b)
    pump()
    log("second drag on the same top: Distance", pp.Distance.Value, "new objects",
        set(o.Name for o in doc.Objects) - names)
    assert set(o.Name for o in doc.Objects) == names, "no new feature"
    assert abs(pp.Distance.Value - (d0 + 3)) < 2 * tol
    assert doc.UndoCount == undo_c + 1 and doc.UndoNames[0] == "Push/Pull"
    doc.undo()
    pump()
    assert abs(pp.Distance.Value - d0) < 1e-9, "undo gives the earlier distance back"

    log("\n=== Clicking it continues it too: typed 2 adds 2 ===")
    a = vp(V(5, 5, 10 + d0))
    tool.mouse_down(a)
    tool.mouse_up(a)
    pump()
    pd._qtest().keyClicks(tool.popup.distance, "2")
    pump()
    pd._qtest().keyClick(tool.popup.distance, QtCore.Qt.Key_Return)
    pump()
    log("after typing 2: Distance", pp.Distance.Value)
    assert set(o.Name for o in doc.Objects) == names
    assert abs(pp.Distance.Value - (d0 + 2)) < 1e-9
    doc.undo()
    pump()

    log("\n=== Dragged back to where it started: the feature is removed ===")
    distancebox.save_grid(True, 1.0)  # lands exactly on 0
    top_z = 10 + d0
    a = vp(V(5, 5, top_z))
    b = vp(V(5, 5, 10.2))
    assert tool.mouse_down(a) is True
    tool.mouse_move(((a[0] + b[0]) / 2, (a[1] + b[1]) / 2))
    tool.mouse_move(b)
    pump()
    log("  at the start position: Distance", pp.Distance.Value, "error", feature_error(pp))
    assert pp.Distance.Value == 0 and not feature_error(pp), "0 passes the shape through"
    assert abs(vol(pp) - 1000) < 1e-6
    tool.mouse_up(b)
    pump()
    distancebox.save_grid(False, 1.0)
    log("released:", tool.panel.info.text(), "Tip", doc.getObject("Body").Tip.Name)
    assert doc.getObject("PushPull") is None
    assert abs(doc.getObject("Body").Tip.Shape.Volume - 1000) < 1e-6
    doc.undo()
    pump()
    pp = doc.getObject("PushPull")
    assert pp is not None and abs(pp.Distance.Value - d0) < 1e-9
    assert doc.getObject("Body").Tip is pp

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

    log("\n=== Snap on, the start of a drag rounds to 0: the face stays put ===")
    # David saw the face jump at the start of every drag with Snap to grid
    # on: at 0 the feature was invalid and showed its creation distance.
    distancebox.save_grid(True, 1.0)
    tip0 = doc.getObject("Body").Tip
    vol0 = vol(tip0)
    names = set(o.Name for o in doc.Objects)
    undo_s = doc.UndoCount
    n = V(0, 0, 1)
    assert tool.mouse_down(vp(V(5, 5, 17))) is True
    top = V(5, 5, 17)
    a = vp(top)
    tool.mouse_move(vp(top + n * 0.3))
    pump()
    log("0.3 mm into the drag: drag_obj", tool.drag_obj, "tip", doc.getObject("Body").Tip.Name,
        "new objects", set(o.Name for o in doc.Objects) - names)
    assert tool.drag is not None and tool.drag_obj is None
    assert set(o.Name for o in doc.Objects) == names
    assert abs(vol(doc.getObject("Body").Tip) - vol0) < 1e-9
    tool.mouse_move(vp(top + n * 1.3))
    pump()
    assert tool.drag_obj is not None and tool.drag_obj.Distance.Value == 1.0
    tool.mouse_move(vp(top + n * 0.2))
    pump()
    assert tool.drag_obj is None and set(o.Name for o in doc.Objects) == names
    tool.mouse_up(vp(top + n * 0.2))
    pump()
    log("released at 0:", tool.panel.info.text())
    assert doc.UndoCount == undo_s and set(o.Name for o in doc.Objects) == names
    distancebox.save_grid(False, 1.0)

    log("\n=== Esc during a drag cancels it ===")
    names = set(o.Name for o in doc.Objects)
    undo1 = doc.UndoCount
    p = V(15, 5, 5)
    a, b = vp(p), vp(p + V(3, 0, 0))
    tool.mouse_down(a)
    tool.mouse_move(b)
    pump()
    # The side face PushPull001 just moved: the drag continues that one.
    log("mid-drag: PushPull001 Distance", pp2.Distance.Value)
    assert pp2.Distance.Value > 6
    tool.escape()
    pump()
    assert set(o.Name for o in doc.Objects) == names and doc.UndoCount == undo1
    assert pp2.Distance.Value == 5.0, "Esc puts the continued feature back"
    assert active_tool() is tool

    log("\n=== Click (no drag): the popup opens at 0 and nothing moves ===")
    top = V(5, 2, 17)  # on the pushed top (height 17)
    a = vp(top)
    names = set(o.Name for o in doc.Objects)
    undo2 = doc.UndoCount
    tip_vol = vol(doc.getObject("Body").Tip)
    tool.mouse_down(a)
    tool.mouse_up(a)
    pump()
    pop = tool.popup
    assert pop is not None and pop.isVisible()
    log("popup opened; box", pop.distance.property("rawValue"), "new objects",
        set(o.Name for o in doc.Objects) - names)
    assert pop.distance.property("rawValue") == 0
    assert set(o.Name for o in doc.Objects) == names, "a click must not create anything"
    assert abs(vol(doc.getObject("Body").Tip) - tip_vol) < 1e-9

    log("\n=== Typing previews; back to 0 removes it; Enter at 0 changes nothing ===")
    pd_qtest = pd._qtest()
    pd_qtest.keyClicks(pop.distance, "3")
    pump()
    pp3 = doc.getObject("PushPull002")
    assert pp3 is not None and abs(pp3.Distance.Value - 3) < 1e-9
    pop.distance.selectAll()
    pd_qtest.keyClicks(pop.distance, "0")
    pump()
    log("typed 3 then 0: objects", sorted(set(o.Name for o in doc.Objects) - names))
    assert set(o.Name for o in doc.Objects) == names
    pd_qtest.keyClick(pop.distance, QtCore.Qt.Key_Return)
    pump()
    assert tool.popup is None and doc.UndoCount == undo2
    log("panel:", tool.panel.info.text())

    log("\n=== Click, type 3, Enter applies ===")
    tool.mouse_down(a)
    tool.mouse_up(a)
    pump()
    pop = tool.popup
    pd_qtest.keyClicks(pop.distance, "3")
    pump()
    pp3 = doc.getObject("PushPull002")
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
    pp_before = set(o.Name for o in doc.Objects if o.Name.startswith("PushPull"))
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
        # The same top face each time, so each drag continues the newest
        # Push/Pull; measure how far the top moved.
        tip = doc.getObject("Body").Tip
        d = max(vv.Point.z for vv in tip.Shape.Vertexes) - z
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
    added = set(o.Name for o in doc.Objects if o.Name.startswith("PushPull")) - pp_before
    log("Push/Pull features added by 12 drags on one face:", sorted(added))
    assert len(added) <= 1, "drags on the same face continue one feature"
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
    # 1.1.4 animates the turn to isometric, so a point projected right
    # after it can be off the part by the time the click arrives (measured).
    # Switch the animation off where FreeCAD offers that; the clicks below
    # also project their points again just before clicking.
    if hasattr(view, "setAnimationEnabled"):
        view.setAnimationEnabled(False)
    view.viewIsometric()
    pump(20)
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

    log("\n=== A quick second click arriving as a double click still opens it ===")
    pump(20)
    a = vp(V(5, 2, z))
    qa = QtCore.QPoint(int(a[0]), int(gl.height() - a[1]))
    assert view.getObjectInfo((int(a[0]), int(a[1]))), "the test click must be on the part"
    # What Qt delivers for a click it takes as the second of a double
    # click: no press, a double-click event, then the release. (QTest's
    # mouseDClick sends a press and the double click but no release, which
    # is not what a mouse produces, so the events are sent by hand.)
    for etype, buttons in ((QtCore.QEvent.MouseButtonDblClick, QtCore.Qt.LeftButton),
                           (QtCore.QEvent.MouseButtonRelease, QtCore.Qt.NoButton)):
        QtGui.QApplication.sendEvent(gl, QtGui.QMouseEvent(
            etype, QtCore.QPointF(qa), QtCore.QPointF(gl.mapToGlobal(qa)),
            QtCore.Qt.LeftButton, buttons, QtCore.Qt.NoModifier))
    pump()
    pop = tool.popup
    log("popup after a double click:", pop is not None)
    assert pop is not None and pop.isVisible()
    pd_qtest.keyClick(pop.distance, QtCore.Qt.Key_Escape)
    pump()
    assert tool.popup is None

    log("\n=== Esc (a real key press in the 3D view) ends the mode ===")
    pd_qtest.keyClick(view.graphicsView(), QtCore.Qt.Key_Escape)
    pump()
    assert active_tool() is None and not Gui.Control.activeDialog()

    log("\n=== Snapping while dragging ===")
    # A 10 mm cube A, a 20 mm tall tower 5 mm to its right, a boss r3 and
    # a coaxial ring (r6, its bottom at z=12) above it.
    sdoc = App.newDocument("SnapTest")
    Gui.ActiveDocument = Gui.getDocument(sdoc.Name)
    A = sdoc.addObject("Part::Box", "A")
    A.Length = A.Width = A.Height = 10
    T = sdoc.addObject("Part::Box", "Tower")
    T.Length, T.Width, T.Height = 10, 10, 20
    T.Placement.Base = V(15, 0, 0)
    B = sdoc.addObject("Part::Cylinder", "Boss")
    B.Radius, B.Height = 3, 10
    B.Placement.Base = V(45, 5, 0)
    R = sdoc.addObject("Part::Cylinder", "Ring")
    R.Radius, R.Height = 6, 2
    R.Placement.Base = V(45, 5, 12)
    W = sdoc.addObject("Part::Box", "Wall")  # in front of A and to its left
    W.Length, W.Width, W.Height = 8, 2, 10
    W.Placement.Base = V(-20, -8, 0)
    sdoc.recompute()
    A, B = pd.as_shape(A), pd.as_shape(B)
    sview = Gui.ActiveDocument.ActiveView
    pump(50)  # let the new document's 3D view get its real size first
    sview.viewIsometric()
    sview.fitAll()
    pump(50)
    log("snap view size", sview.getSize(), "corner at", sview.getPointOnViewport(V(15, 0, 20)),
        "A top at", sview.getPointOnViewport(V(5, 5, 10)))
    Gui.Selection.clearSelection()
    Gui.runCommand("Freehand_PushPull")
    stool = active_tool()
    assert stool is not None and stool.view is sview

    def svp(p):
        return sview.getPointOnViewport(p)

    last_raw = []

    def drag_to(press, release_screen, label, release=True):
        a = svp(press)
        assert stool.mouse_down(a) is True, label
        mid = ((a[0] + release_screen[0]) / 2, (a[1] + release_screen[1]) / 2)
        stool.mouse_move(mid)
        pump()
        sn = stool.last_snap
        log("  [%s] mid: raw %.3f snap %s" % (label, stool._raw_distance(mid),
            sn and (sn.label, sn.distance)))
        stool.mouse_move(release_screen)
        pump()
        snap = stool.last_snap
        log("  [%s] end: raw %.3f snap %s" % (label, stool._raw_distance(release_screen),
            snap and (snap.label, snap.distance)))
        last_raw[:] = [stool._raw_distance(release_screen), stool.pixels_per_mm_along_drag()]
        if not release:
            stool.escape()
            pump()
            return snap
        stool.mouse_up(release_screen)
        pump()
        log("  [%s] panel: %s" % (label, stool.panel.info.text()))
        return snap

    def newest():
        return [o for o in sdoc.Objects if o.Name.startswith("PushPull")][-1]

    # 0. A's top, cursor over the middle of the tower's top face (parallel,
    #    flush at 10): a face snaps only when the mouse's own distance is
    #    within FACE_SNAP_PX of it, so dragging over it stays free.
    from freehand.tool import FACE_SNAP_PX
    names = set(o.Name for o in sdoc.Objects)
    m = svp(V(20, 5, 20))
    snap = drag_to(V(5, 5, 10), m, "A top over tower top", release=False)
    raw, ppm = last_raw
    assert set(o.Name for o in sdoc.Objects) == names, "Esc leaves nothing"
    near = abs(raw - 10) * ppm <= FACE_SNAP_PX
    log("over the tower's top face: raw %.2f (%.0f px from flush), snap %s" % (
        raw, abs(raw - 10) * ppm, snap and (snap.label, snap.distance)))
    assert (snap is not None) == near
    if near:
        assert snap.label.startswith("Tower.Face") and snap.distance == 10

    # 1. A's top, cursor 3 px from the tower's top corner: exactly flush.
    c = svp(V(15, 0, 20))
    snap = drag_to(V(5, 5, 10), (c[0] + 3, c[1] - 2), "A top")
    pa = newest()
    log("A top to tower corner:", pa.Distance.Value, "snap", snap and snap.label)
    assert snap is not None and "Vertex" in snap.label
    assert abs(pa.Distance.Value - 10) < 1e-9
    log("panel:", stool.panel.info.text())
    assert "flush with Tower.Vertex" in stool.panel.info.text()
    assert sdoc.UndoNames[0] == "Push/Pull"

    # 2. A's front face (y=0, facing -y) toward the middle of the wall's
    #    back top edge (y=-6, parallel): exactly 6.
    e = svp(V(-16, -6, 10))
    snap = drag_to(V(5, 0, 5), (e[0], e[1] + 1), "A front")
    pb = newest()
    log("A front to wall edge:", pb.Distance.Value, "snap", snap and snap.label)
    assert snap is not None and snap.label.startswith("Wall.Edge")
    assert abs(pb.Distance.Value - 6) < 1e-9

    # 4. The boss's side outward, cursor on the ring's bottom circle
    #    (coaxial): exactly radius 6, distance 3.
    ang = math.radians(-60)
    u = V(math.cos(ang), math.sin(ang), 0)
    ring_pt = svp(V(45, 5, 12) + u * 6)
    snap = drag_to(V(45, 5, 5) + u * 3, ring_pt, "boss side")
    pc = newest()
    r = [fc.Surface.Radius for fc in pc.Shape.Faces if isinstance(fc.Surface, Part.Cylinder)]
    log("boss to ring circle:", pc.Distance.Value, "radii", r, "snap", snap and snap.label)
    assert snap is not None and snap.label.startswith("Ring.")
    assert abs(pc.Distance.Value - 3) < 1e-9 and any(abs(x - 6) < 1e-9 for x in r)

    stool.escape()
    pump()
    assert active_tool() is None
    assert active_tool() is None and not Gui.Control.activeDialog()
    assert Gui.isCommandActive("Freehand_PushPull") is True

    log("\nAll assertions passed.")
except Exception:
    log(traceback.format_exc())
finally:
    out.close()
    os._exit(0)
