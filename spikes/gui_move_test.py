"""GUI test for the Move mode (freehand/move.py).

Needs a real OpenGL view, so it runs under Xvfb on xcb like
gui_drag_test.py (see there for the command lines). Results go to
spikes/gui_move_test_out.txt, ending in "All assertions passed."
"""
import os
import sys
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)

import FreeCAD as App
import FreeCADGui as Gui

V = App.Vector
out = open(os.path.join(HERE, "gui_move_test_out.txt"), "w")


def log(*a):
    out.write(" ".join(str(x) for x in a) + "\n")
    out.flush()


def pump(n=10):
    from PySide import QtGui
    for _ in range(n):
        QtGui.QApplication.processEvents()


def close(a, b, tol=1e-9):
    return (a - b).Length <= tol


try:
    import InitGui  # noqa: F401
    Gui.activateWorkbench("FreehandWorkbench")
    import panel_driver as pd  # noqa: F401  (Qt warning filter)
    from PySide import QtCore, QtGui
    from freehand import distancebox
    from freehand.tool import active_tool
    distancebox.save_grid(False, 1.0)
    qt = pd._qtest()

    mw = Gui.getMainWindow()
    mw.move(0, 0)
    mw.resize(1400, 1000)
    mw.show()
    pump()
    doc = App.newDocument("MoveTest")
    Gui.ActiveDocument = Gui.getDocument(doc.Name)
    A = doc.addObject("Part::Box", "A")
    A.Length = A.Width = A.Height = 10
    T = doc.addObject("Part::Box", "Tower")
    T.Length, T.Width, T.Height = 10, 10, 20
    T.Placement.Base = V(15, 0, 0)
    body = doc.addObject("PartDesign::Body", "Body")
    body.Placement.Base = V(40, 0, 0)
    pbox = body.newObject("PartDesign::AdditiveBox", "PBox")
    pbox.Length = pbox.Width = pbox.Height = 8
    doc.recompute()
    view = Gui.ActiveDocument.ActiveView
    if hasattr(view, "setAnimationEnabled"):
        view.setAnimationEnabled(False)
    pump(50)
    view.viewIsometric()
    view.fitAll()
    pump(50)

    def vp(p):
        return view.getPointOnViewport(p)

    def toward(p, q, px=2):
        """Viewport point px pixels from p's projection toward q's."""
        a, b = vp(p), vp(q)
        dx, dy = b[0] - a[0], b[1] - a[1]
        d = max((dx * dx + dy * dy) ** 0.5, 1e-9)
        return (a[0] + dx / d * px, a[1] + dy / d * px)

    log("=== The Move command starts the mode ===")
    assert Gui.isCommandActive("Freehand_Move") is True
    Gui.runCommand("Freehand_Move")
    tool = active_tool()
    assert tool is not None and tool.NAME == "Move"
    assert Gui.isCommandActive("Freehand_Move") is False
    assert Gui.isCommandActive("Freehand_PushPull") is False

    def drag(a, b, steps=4):
        assert tool.mouse_down(a) is True
        for i in range(1, steps + 1):
            tool.mouse_move((a[0] + (b[0] - a[0]) * i / steps, a[1] + (b[1] - a[1]) * i / steps))
            pump(3)
        snap = tool.last_snap
        tool.mouse_up(b)
        pump()
        return snap

    log("\n=== Slide A by (7, 3) on its top face ===")
    undo0 = doc.UndoCount
    p = V(5, 5, 10)
    snap = drag(vp(p), vp(p + V(7, 3, 0)))
    b = A.Placement.Base
    log("A placement", b, "snap", snap and snap.label, "panel:", tool.panel.info.text())
    ppm = tool._px_per_mm_side() if tool.drag else None
    assert snap is None
    assert abs(b.z) < 1e-9, "a slide on the top face stays level"
    assert abs(b.x - 7) < 0.2 and abs(b.y - 3) < 0.2, "within a pixel or two"
    assert doc.UndoCount == undo0 + 1 and doc.UndoNames[0] == "Move"
    doc.undo()
    pump()
    assert close(A.Placement.Base, V(0, 0, 0))

    log("\n=== Grab A's corner, drop it on the tower's corner: exact ===")
    corner = V(10, 0, 10)
    a = toward(corner, V(5, 5, 10))     # just inside A's top face, near the corner
    target = V(15, 0, 20)
    snap = drag(a, toward(target, V(20, 5, 20), 3))
    log("A placement", A.Placement.Base, "snap", snap and snap.label)
    assert snap is not None and "corner" in snap.label and snap.label.startswith("Tower")
    assert close(A.Placement.Base, target - corner)
    doc.undo()
    pump()

    log("\n=== Drop A's corner on the middle of the tower's top front edge ===")
    mid = V(20, 0, 20)
    snap = drag(a, vp(mid))
    log("A placement", A.Placement.Base, "snap", snap and snap.label)
    assert snap is not None and "midpoint" in snap.label
    assert close(A.Placement.Base, mid - corner)
    doc.undo()
    pump()

    log("\n=== Grid snap (5 mm) on a slide ===")
    distancebox.save_grid(True, 5.0)
    p = V(5, 5, 10)
    drag(vp(p), vp(p + V(6.6, 1.2, 0)))
    log("A placement", A.Placement.Base)
    assert close(A.Placement.Base, V(5, 0, 0))
    distancebox.save_grid(False, 1.0)
    doc.undo()
    pump()

    log("\n=== A Body moves as a whole (its features keep their placement) ===")
    p = V(44, 4, 8)
    drag(vp(p), vp(p + V(0, 6, 0)))
    log("Body placement", body.Placement.Base, "PBox placement", pbox.Placement.Base)
    assert abs(body.Placement.Base.y - 6) < 0.2 and abs(body.Placement.Base.x - 40) < 0.2
    assert close(pbox.Placement.Base, V(0, 0, 0))
    doc.undo()
    pump()

    log("\n=== Esc mid-drag puts it back with no undo step ===")
    undo1 = doc.UndoCount
    p = V(5, 5, 10)
    a = vp(p)
    tool.mouse_down(a)
    tool.mouse_move(vp(p + V(4, 0, 0)))
    pump()
    assert not close(A.Placement.Base, V(0, 0, 0))
    tool.escape()
    pump()
    assert close(A.Placement.Base, V(0, 0, 0)) and doc.UndoCount == undo1
    assert active_tool() is tool

    log("\n=== Click: the popup opens at 0; X 5, Y 2, Enter ===")
    a = vp(V(5, 5, 10))
    tool.mouse_down(a)
    tool.mouse_up(a)
    pump()
    pop = tool.popup
    assert pop is not None and pop.isVisible()
    assert close(A.Placement.Base, V(0, 0, 0)) and doc.UndoCount == undo1
    qt.keyClicks(pop.boxes[0].widget, "5")
    pump()
    assert close(A.Placement.Base, V(5, 0, 0))
    pop.boxes[1].widget.selectAll()
    qt.keyClicks(pop.boxes[1].widget, "2")
    pump()
    qt.keyClick(pop.boxes[1].widget, QtCore.Qt.Key_Return)
    pump()
    log("A placement", A.Placement.Base, "undo", doc.UndoNames[:1])
    assert tool.popup is None and close(A.Placement.Base, V(5, 2, 0))
    assert doc.UndoCount == undo1 + 1 and doc.UndoNames[0] == "Move"
    doc.undo()
    pump()

    log("\n=== Real mouse events (Blender style): drag A ===")
    view.setNavigationType("Gui::BlenderNavigationStyle")
    gl = view.graphicsView().viewport()
    h = gl.height()
    rot0 = view.getCameraOrientation()
    # Toward empty space on the left (to the right, the path ends over the
    # tower's edge on screen and rightly snaps to it).
    p = V(5, 5, 10)
    a, b = vp(p), vp(p + V(-6, 0, 0))
    qa = QtCore.QPoint(int(a[0]), int(h - a[1]))
    qb = QtCore.QPoint(int(b[0]), int(h - b[1]))
    qt.mousePress(gl, QtCore.Qt.LeftButton, QtCore.Qt.NoModifier, qa)
    for i in range(1, 9):
        q = qa + (qb - qa) * (i / 8)
        QtGui.QApplication.sendEvent(gl, QtGui.QMouseEvent(
            QtCore.QEvent.MouseMove, QtCore.QPointF(q), QtCore.QPointF(gl.mapToGlobal(q)),
            QtCore.Qt.NoButton, QtCore.Qt.LeftButton, QtCore.Qt.NoModifier))
        pump(3)
    qt.mouseRelease(gl, QtCore.Qt.LeftButton, QtCore.Qt.NoModifier, qb)
    pump()
    log("A placement", A.Placement.Base, "camera moved",
        not view.getCameraOrientation().isSame(rot0, 1e-9), "selection", Gui.Selection.getSelection())
    assert abs(A.Placement.Base.x + 6) < 0.3 and abs(A.Placement.Base.y) < 0.3
    assert abs(A.Placement.Base.z) < 1e-9
    assert view.getCameraOrientation().isSame(rot0, 1e-9)
    assert not Gui.Selection.getSelection()

    log("\n=== Esc ends the mode ===")
    tool.escape()
    pump()
    assert active_tool() is None and not Gui.Control.activeDialog()

    log("\nAll assertions passed.")
except Exception:
    log(traceback.format_exc())
finally:
    out.close()
    os._exit(0)
