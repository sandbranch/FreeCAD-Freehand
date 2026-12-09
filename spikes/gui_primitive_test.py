"""GUI test: Push/Pull on a plain Part::Box or Part::Cylinder changes the
primitive itself (freehand/primitive.py): no Body, no base feature, nothing
hidden. Needs a real OpenGL view for the drags, so run it like
gui_drag_test.py (Xvfb, QT_QPA_PLATFORM=xcb):

    xvfb-run -a -s "-screen 0 1600x1200x24" env QT_QPA_PLATFORM=xcb \\
        freecad spikes/gui_primitive_test.py

Writes gui_primitive_test_out.txt next to this file, ending in
"All assertions passed." only if every check ran clean.
"""

import os
import sys
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)
out = open(os.path.join(HERE, "gui_primitive_test_out.txt"), "w")


def log(*a):
    out.write(" ".join(str(x) for x in a) + "\n")
    out.flush()


def close(a, b, tol=1e-6):
    return abs(a - b) <= tol


try:
    import FreeCAD as App
    import FreeCADGui as Gui
    import Part
    from PySide import QtGui

    import InitGui  # noqa: F401  registers the commands
    Gui.activateWorkbench("FreehandWorkbench")
    import panel_driver as pd
    from freehand import distancebox
    from freehand.tool import active_tool
    from freehand.placement import global_placement

    V = App.Vector

    def pump(n=10):
        for _ in range(n):
            QtGui.QApplication.processEvents()

    distancebox.save_grid(False, 1.0)
    mw = Gui.getMainWindow()
    mw.move(0, 0)
    mw.resize(1400, 1000)
    mw.show()
    pump()

    doc = App.newDocument("PrimitiveTest")
    Gui.ActiveDocument = Gui.getDocument(doc.Name)
    view = Gui.ActiveDocument.ActiveView
    try:
        view.setAnimationEnabled(False)   # 1.1.4 animates viewIsometric
    except Exception:
        pass
    box = doc.addObject("Part::Box", "Box")
    box.Length = box.Width = box.Height = 10
    tower = doc.addObject("Part::Box", "Tower")
    tower.Length = tower.Width = 4
    tower.Height = 17
    tower.Placement.Base = V(-10, 0, 0)
    cyl = doc.addObject("Part::Cylinder", "Post")
    cyl.Radius, cyl.Height = 3, 10
    cyl.Placement.Base = V(30, 5, 0)
    doc.recompute()
    doc.UndoMode = 1
    pump(50)
    view.viewIsometric()
    view.fitAll()
    pump(50)
    vp = view.getPointOnViewport
    names = sorted(o.Name for o in doc.Objects)

    def dims():
        return (box.Length.Value, box.Width.Value, box.Height.Value)

    def same_objects():
        return sorted(o.Name for o in doc.Objects) == names

    Gui.Selection.clearSelection()
    Gui.runCommand("Freehand_PushPull")
    tool = active_tool()

    def drag(p, q, release=True):
        tool.mouse_down(vp(p))
        tool.mouse_move(vp((p + q) * 0.5))
        pump(3)
        tool.mouse_move(vp(q))
        pump(3)
        if release:
            tool.mouse_up(vp(q))
        else:
            tool.escape()
        pump()

    log("=== drag a box's top: Height changes, no new object ===")
    undo0 = doc.UndoCount
    drag(V(5, 5, 10), V(5, 5, 14))
    log("dims", dims(), "objects", sorted(o.Name for o in doc.Objects), "undo +", doc.UndoCount - undo0)
    assert same_objects(), "no Body, base feature or PushPull may be added"
    assert abs(box.Height.Value - 14) < 0.3 and box.Length.Value == 10
    assert box.Placement.Base == V(0, 0, 0)
    assert doc.UndoCount - undo0 == 1 and doc.UndoNames[0] == "Push/Pull"
    assert box.ViewObject.Visibility is True
    doc.undo()
    pump()
    log("undo:", dims())
    assert dims() == (10, 10, 10)

    log("\n=== the distance is shown next to the cursor while dragging ===")
    a, b = vp(V(5, 5, 10)), vp(V(5, 5, 13))
    tool.mouse_down(a)
    tool.mouse_move(b)
    pump(5)
    ro = tool.readout
    w = tool.widget
    dpr = w.devicePixelRatioF()
    cursor = (b[0] / dpr, w.height() - b[1] / dpr)
    log("readout visible", ro.isVisible(), "text", repr(ro.text()), "at", ro.x(), ro.y(), "cursor", cursor)
    assert ro.isVisible() and ro.text().endswith("mm") and abs(float(ro.text().split()[0]) - 3) < 0.3
    assert 0 < ro.x() - cursor[0] <= 40 and 0 < ro.y() - cursor[1] <= 40
    shot = os.environ.get("FREEHAND_SHOT")
    if shot:
        mw.grab().save(shot)
    tool.mouse_up(b)
    pump()
    assert not ro.isVisible(), "the readout goes away on release"
    doc.undo()
    pump()
    assert dims() == (10, 10, 10)

    log("\n=== drag the front (-y) face out: Width grows, the back face stays ===")
    drag(V(5, 0, 5), V(5, -3, 5))
    bb = box.Shape.BoundBox
    log("dims", dims(), "base", box.Placement.Base, "y span", bb.YMin, bb.YMax)
    assert same_objects()
    assert abs(box.Width.Value - 13) < 0.3
    assert close(bb.YMax, 10) and close(bb.YMin, -(box.Width.Value - 10))
    doc.undo()
    pump()
    assert dims() == (10, 10, 10) and box.Placement.Base == V(0, 0, 0)

    log("\n=== Esc mid-drag leaves it as it was, no undo step ===")
    undo0 = doc.UndoCount
    drag(V(5, 5, 10), V(5, 5, 16), release=False)
    log("dims", dims(), "undo +", doc.UndoCount - undo0)
    assert dims() == (10, 10, 10) and doc.UndoCount == undo0

    log("\n=== a pull past the bottom is refused with the reason ===")
    drag(V(5, 5, 10), V(5, 5, -15))
    log("dims", dims(), "message:", tool.panel.info.text())
    assert dims() == (10, 10, 10) and doc.UndoCount == undo0
    assert "must stay above 0" in tool.panel.info.text()

    log("\n=== snapping: the top lands flush with the tower's corner, exactly ===")
    drag(V(5, 5, 10), V(-6, 4, 17))
    log("Height", box.Height.Value, "message:", tool.panel.info.text())
    assert box.Height.Value == 17 and "flush with Tower" in tool.panel.info.text()
    doc.undo()
    pump()

    log("\n=== click: the popup types an exact value ===")
    a = vp(V(5, 5, 10))
    tool.mouse_down(a)
    tool.mouse_up(a)
    pump()
    assert tool.popup is not None and dims() == (10, 10, 10)
    pd._qtest().keyClicks(tool.popup.distance, "2.5")
    pump()
    tool.popup.finish(apply=True)
    pump()
    log("Height", box.Height.Value)
    assert box.Height.Value == 12.5 and same_objects()
    doc.undo()
    pump()

    log("\n=== drag a cylinder's round side: Radius changes ===")
    drag(V(30, 2, 5), V(30, 0, 5))
    log("Radius", cyl.Radius.Value, "Height", cyl.Height.Value)
    assert abs(cyl.Radius.Value - 5) < 0.3 and cyl.Height.Value == 10 and same_objects()
    assert cyl.Placement.Base == V(30, 5, 0)
    doc.undo()
    pump()

    log("\n=== a face pointing at the camera drags at a sane scale ===")
    # From behind, the post's +y side faces the camera: 1 mm along its normal
    # is a fraction of a pixel. Measured before the fix: a 24 px move made
    # the radius 309 mm. A move worth 3 mm sideways must give a few mm.
    view.viewRear()
    view.fitAll()
    pump(30)
    vp = view.getPointOnViewport
    # The normal points straight at the camera, so its screen direction is
    # noise (the same drag pushed +3 on 26.3 and -3 on 1.1.4 before the
    # "up pushes" rule): moving up 3 mm must push about 3, on every
    # version, and moving sideways must do almost nothing.
    a = vp(V(30, 8, 5))
    up, side = vp(V(30, 8, 8)), vp(V(27, 8, 5))
    tool.mouse_down(a)
    tool.mouse_move(up)
    pump(3)
    raw_up, raw_side = tool._raw_distance(up), tool._raw_distance(side)
    log("raw distance up", raw_up, "sideways", raw_side)
    tool.escape()
    pump()
    assert 2 <= raw_up <= 4, raw_up
    assert abs(raw_side) <= 0.5, raw_side
    assert cyl.Radius.Value == 3
    tool.escape()
    pump()
    view.viewIsometric()
    view.fitAll()
    pump(30)
    vp = view.getPointOnViewport

    log("\n=== select first: the task panel edits the primitive, OK is one step ===")
    top = [f"Face{i + 1}" for i, f in enumerate(box.Shape.Faces) if f.normalAt(0, 0).z > 0.99][0]
    undo0 = doc.UndoCount
    Gui.Selection.addSelection(doc.Name, box.Name, top)
    Gui.runCommand("Freehand_PushPull")
    pump()
    assert pd.active_panel() is not None and box.Height.Value == 15
    pd.type_distance(3.0)
    log("preview Height", box.Height.Value)
    assert box.Height.Value == 13
    corner = [f"Vertex{i + 1}" for i, v in enumerate(tower.Shape.Vertexes) if v.Point.z > 16][0]
    pd.pick(doc.Name, tower.Name, corner)    # a top corner of the tower
    log("Up to the tower's corner: Height", box.Height.Value, pd.panel().pick_info.text())
    assert box.Height.Value == 17
    pd.press_ok()
    pump()
    assert pd.active_panel() is None and Gui.Control.activeDialog() is False
    assert doc.UndoCount - undo0 == 1 and same_objects()
    log("\n=== ... and Cancel puts it back ===")
    Gui.Selection.addSelection(doc.Name, box.Name, top)
    Gui.runCommand("Freehand_PushPull")
    pump()
    assert box.Height.Value == 22
    pd.press_cancel()
    pump()
    assert box.Height.Value == 17 and doc.UndoCount - undo0 == 1

    log("\n=== a rotated box inside a placed App::Part: global geometry ===")
    part = doc.addObject("App::Part", "Part")
    part.Placement = App.Placement(V(0, 100, 0), App.Rotation(V(0, 0, 1), 90))
    r = doc.addObject("Part::Box", "Rot")
    r.Length = r.Width = r.Height = 10
    r.Placement = App.Placement(V(0, 0, 0), App.Rotation(V(1, 0, 0), 90))
    part.addObject(r)
    doc.recompute()

    def global_shape():
        s = r.Shape.copy()
        s.Placement = global_placement(r)
        return s
    g0 = global_shape()
    # Local -z (Height, the shifting side) and the face opposite it.
    for i, f in enumerate(g0.Faces):
        local_n = global_placement(r).Rotation.inverted().multVec(f.normalAt(0, 0))
        if local_n.z < -0.99:
            neg, neg_n = f"Face{i + 1}", f.normalAt(0, 0)
        if local_n.z > 0.99:
            opp_c = f.CenterOfMass
    Gui.Selection.clearSelection()
    Gui.Selection.addSelection(doc.Name, part.Name, f"{r.Name}.{neg}")
    Gui.runCommand("Freehand_PushPull")
    pump()
    pd.type_distance(4.0)
    pd.press_ok()
    pump()
    g1 = global_shape()
    moved = [f for f in g1.Faces if f.normalAt(0, 0).dot(neg_n) > 0.99][0].CenterOfMass
    stayed = [f for f in g1.Faces if f.normalAt(0, 0).dot(neg_n) < -0.99][0].CenterOfMass
    log("Height", r.Height.Value, "outward", neg_n, "pushed face moved",
        (moved - g0.getElement(neg).CenterOfMass).dot(neg_n), "opposite moved",
        (stayed - opp_c).Length)
    assert r.Height.Value == 14
    assert close((moved - g0.getElement(neg).CenterOfMass).dot(neg_n), 4)
    assert close((stayed - opp_c).Length, 0)
    assert close(g1.Volume, 1400)
    assert r.InList == [part] and len([o for o in doc.Objects if o.TypeId == "PartDesign::Body"]) == 0

    log("\n=== cone, sphere and torus: edited in place, Up to a point ===")
    cone = doc.addObject("Part::Cone", "Cone")
    cone.Radius1, cone.Radius2, cone.Height = 5, 2, 6
    cone.Placement.Base = V(-30, -40, 0)
    ball = doc.addObject("Part::Sphere", "Ball")
    ball.Radius = 5
    ball.Placement.Base = V(0, -80, 0)
    ring = doc.addObject("Part::Torus", "Ring")
    ring.Radius1, ring.Radius2 = 10, 2
    ring.Placement.Base = V(0, 80, 0)
    for name, at in (("ConeMark", V(-24, -40, 3)), ("BallMark", V(0, -80, 0) + V(1, 2, 2).normalize() * 8),
                     ("RingMark", V(10, 80, 3))):
        m = doc.addObject("Part::Vertex", name)
        m.X, m.Y, m.Z = at.x, at.y, at.z
    doc.recompute()
    before = sorted(o.Name for o in doc.Objects)
    for obj, surface, mark in ((cone, Part.Cone, "ConeMark"), (ball, Part.Sphere, "BallMark"),
                               (ring, Part.Toroid, "RingMark")):
        sub = [f"Face{i + 1}" for i, f in enumerate(obj.Shape.Faces) if isinstance(f.Surface, surface)][0]
        Gui.Selection.clearSelection()
        Gui.Selection.addSelection(doc.Name, obj.Name, sub)
        Gui.runCommand("Freehand_PushPull")
        pump()
        pd.pick(doc.Name, mark, "Vertex1")
        log(obj.Name, "Up to:", pd.panel().pick_info.text())
        pd.press_ok()
        pump()
    # The mark is at radius 6 at mid-height, where the cone's radius was
    # 3.5: every radius grows by 2.5 and the height stays.
    grow = 6 - 3.5
    log("cone radii", cone.Radius1.Value, cone.Radius2.Value, "ball", ball.Radius.Value,
        "ring tube", ring.Radius2.Value)
    assert close(cone.Radius1.Value, 5 + grow) and close(cone.Radius2.Value, 2 + grow)
    assert close(cone.Height.Value, 6)
    assert close(ball.Radius.Value, 8) and close(ring.Radius2.Value, 3) and close(ring.Radius1.Value, 10)
    assert sorted(o.Name for o in doc.Objects) == before, "no Body or feature added"

    log("\n=== through a Link: the clicked copy's placement is used ===")
    # A Link to a 10x6x4 box, rotated 90 degrees about X and moved: the
    # box's local top (Height) faces global -y on the Link. Placed from the
    # box's own parents instead of the click path, the face would be read
    # in the wrong frame and the wrong dimension would change.
    src = doc.addObject("Part::Box", "LinkedBox")
    src.Length, src.Width, src.Height = 10, 6, 4
    src.Placement.Base = V(0, 150, 0)
    link = doc.addObject("App::Link", "BoxLink")
    link.LinkedObject = src
    link.Placement = App.Placement(V(60, 150, 0), App.Rotation(V(1, 0, 0), 90))
    doc.recompute()
    lshape = link.getSubObject("")
    lface = [f"Face{i + 1}" for i, f in enumerate(lshape.Faces) if f.normalAt(0, 0).y < -0.99][0]
    y0 = lshape.getElement(lface).CenterOfMass.y
    Gui.Selection.clearSelection()
    Gui.Selection.addSelection(doc.Name, link.Name, lface)
    Gui.runCommand("Freehand_PushPull")
    pump()
    pd.type_distance(3.0)
    pd.press_ok()
    pump()
    y1 = link.getSubObject("").getElement(lface).CenterOfMass.y
    log("linked box", src.Length.Value, src.Width.Value, src.Height.Value,
        "| link face y", y0, "->", y1)
    assert (src.Length.Value, src.Width.Value, src.Height.Value) == (10, 6, 7)
    assert close(y1 - y0, -3), "the clicked face moves 3 mm along its own normal"
    assert not [o for o in doc.Objects if o.Name.startswith("PushPull") and o.InList and
                o.InList[0].BaseFeature in (src, link)]

    log("\n=== not editable as a primitive: the Body path ===")
    e = doc.addObject("Part::Box", "Bound")
    e.Length = e.Width = 10
    e.setExpression("Height", "Box.Length")
    e.Placement.Base = V(0, -40, 0)
    half = doc.addObject("Part::Cylinder", "Half")
    half.Radius, half.Height, half.Angle = 5, 10, 180
    half.Placement.Base = V(30, -40, 0)
    doc.recompute()
    for obj, pick in ((e, lambda f: f.normalAt(0, 0).z > 0.99),
                      (half, lambda f: isinstance(f.Surface, Part.Plane)
                       and abs(f.normalAt(0, 0).z) < 0.01)):
        sub = [f"Face{i + 1}" for i, f in enumerate(obj.Shape.Faces) if pick(f)][0]
        before = set(o.Name for o in doc.Objects)
        Gui.Selection.clearSelection()
        Gui.Selection.addSelection(doc.Name, obj.Name, sub)
        Gui.runCommand("Freehand_PushPull")
        pump()
        pd.type_distance(2.0)
        pd.press_ok()
        pump()
        new = set(o.Name for o in doc.Objects) - before
        log(obj.Name, sub, "added", sorted(new))
        assert any(n.startswith("PushPull") for n in new) and any(n.startswith("Body") for n in new)

    log("\nAll assertions passed.")
except Exception:
    log(traceback.format_exc())
finally:
    out.close()
    os._exit(0)
