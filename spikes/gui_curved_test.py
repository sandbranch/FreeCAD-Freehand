"""GUI regression test for curved-face push-pull through the real command
(CLAUDE.md Spike 6): IsActive() accepts cylindrical faces and refuses a
B-spline face, Activated() widens a Pocket-made hole in a PartDesign Body
that has a non-identity Placement (selected faces must be read in the right
frame), and pushes a loose placed cylinder (auto-wrap into a new Body).
Also Up to on round faces through the task panel: picking a vertex, a
coaxial circle or a coaxial cylinder face sets the new radius of a boss,
a hole, a cone, a sphere and a torus; a flat face is refused.
Saves a screenshot to spikes/gui_curved_screenshot.png except on the
offscreen platform (no GL there in the AppImage; see the comment at the end).

Needs GUI-mode FreeCAD (not freecadcmd). Locally:
  xvfb-run -a -s "-screen 0 1600x1200x24" flatpak run --socket=x11 \\
      --env=QT_QPA_PLATFORM=xcb org.freecad.FreeCAD spikes/gui_curved_test.py
In CI: QT_QPA_PLATFORM=offscreen squashfs-root/usr/bin/freecad spikes/gui_curved_test.py

GUI mode sends print() to the Report view and exits 0 on exceptions, so
results go to spikes/gui_curved_test_out.txt, ending in
"All assertions passed." on success (see CLAUDE.md Spike 4 and "CI").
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
import Sketcher

V = App.Vector
PI = math.pi
out = open(os.path.join(HERE, "gui_curved_test_out.txt"), "w")


def log(*a):
    out.write(" ".join(str(x) for x in a) + "\n")
    out.flush()


def face_name(obj, cls):
    for i, f in enumerate(obj.Shape.Faces):
        if isinstance(f.Surface, cls):
            return f"Face{i + 1}"
    return None


def run_command_with_distance(value):
    """Run the command, type the distance into its task panel, press OK."""
    Gui.runCommand("Freehand_PushPull")
    pd.type_distance(value)
    pd.press_ok()
    assert pd.active_panel() is None, "OK did not close the task panel"


try:
    log("GuiUp:", App.GuiUp)
    import InitGui  # noqa: F401
    Gui.activateWorkbench("FreehandWorkbench")
    import panel_driver as pd

    doc = App.newDocument("GuiCurvedTest")
    Gui.ActiveDocument = Gui.getDocument(doc.Name)

    # A Body placed away from the origin and rotated, holding Pad + Pocket.
    body = doc.addObject("PartDesign::Body", "Body")
    body.Placement = App.Placement(V(12, -6, 3), App.Rotation(V(0, 0, 1), 20))
    sk = body.newObject("Sketcher::SketchObject", "Sketch")
    sk.AttachmentSupport = (body.Origin.OriginFeatures[3], [""])  # XY_Plane
    sk.MapMode = "FlatFace"
    pts = [V(0, 0, 0), V(40, 0, 0), V(40, 30, 0), V(0, 30, 0)]
    for i in range(4):
        sk.addGeometry(Part.LineSegment(pts[i], pts[(i + 1) % 4]))
    for i in range(4):
        sk.addConstraint(Sketcher.Constraint("Coincident", i, 2, (i + 1) % 4, 1))
    pad = body.newObject("PartDesign::Pad", "Pad")
    pad.Profile = sk
    pad.Length = 8
    sk2 = body.newObject("Sketcher::SketchObject", "HoleSketch")
    sk2.AttachmentSupport = (body.Origin.OriginFeatures[3], [""])
    sk2.MapMode = "FlatFace"
    sk2.AttachmentOffset = App.Placement(V(0, 0, 8), App.Rotation())
    sk2.addGeometry(Part.Circle(V(20, 15, 0), V(0, 0, 1), 4))
    pocket = body.newObject("PartDesign::Pocket", "Pocket")
    pocket.Profile = sk2
    pocket.Type = "ThroughAll"
    doc.recompute()
    # The GUI Pad/Pocket commands hide their profile sketches; scripted ones
    # don't, and a visible r=4 sketch circle looked like a seam ring in the
    # first screenshot.
    sk.ViewObject.Visibility = False
    sk2.ViewObject.Visibility = False
    base_vol = 40 * 30 * 8
    pv = pocket.Shape.Volume
    log("pocketed plate vol:", pv, "expect", base_vol - PI * 16 * 8)
    assert abs(pv - (base_vol - PI * 16 * 8)) < 1e-6

    log("\n=== IsActive(): cylindrical hole face ===")
    Gui.Selection.clearSelection()
    hole = face_name(pocket, Part.Cylinder)
    Gui.Selection.addSelection(doc.Name, pocket.Name, hole)
    sel = Gui.Selection.getSelectionEx()[0]
    sub = sel.SubObjects[0]
    log("selected", hole, "surface", type(sub.Surface).__name__,
        "SubObject centre", sub.Surface.Center, "feature-shape centre",
        pocket.Shape.getElement(hole).Surface.Center)
    active = Gui.isCommandActive("Freehand_PushPull")
    log("IsActive():", active, "(expect True)")
    assert active is True

    log("\n=== Activated(): pull the hole 1.5 in the placed Body ===")
    run_command_with_distance(-1.5)
    doc.recompute()
    pp = doc.getObject("PushPull")
    assert pp is not None, "command created no PushPull"
    shape = pp.Shape
    exp = base_vol - PI * 5.5 ** 2 * 8
    log("PushPull:", pp.State, "valid", shape.isValid(), "vol", shape.Volume, "expect", exp)
    assert shape.isValid() and abs(shape.Volume - exp) < 1e-6
    assert pp.getParentGeoFeatureGroup() is body and body.Tip is pp
    assert pp.TargetSurface == "Cylinder"
    vis = {o.Name: o.ViewObject.Visibility for o in (pad, pocket, pp)}
    log("visibility:", vis)
    assert vis == {"Pad": False, "Pocket": False, "PushPull": True}

    log("\n=== loose placed cylinder: auto-wrap into a new Body, push +1 ===")
    cyl = doc.addObject("Part::Cylinder", "Boss")
    cyl.Radius = 4
    cyl.Height = 12
    cyl.Placement = App.Placement(V(-25, 10, 0), App.Rotation(V(1, 0, 0), 30))
    doc.recompute()
    cyl = pd.as_shape(cyl)   # the Body path; a plain cylinder edits its Radius
    Gui.Selection.clearSelection()
    Gui.Selection.addSelection(doc.Name, cyl.Name, face_name(cyl, Part.Cylinder))
    assert Gui.isCommandActive("Freehand_PushPull") is True
    run_command_with_distance(1.0)
    doc.recompute()
    pp2 = doc.getObject("PushPull001")
    assert pp2 is not None
    s2 = pp2.Shape
    log("PushPull001 vol", s2.Volume, "expect", PI * 25 * 12, "valid", s2.isValid())
    assert s2.isValid() and abs(s2.Volume - PI * 25 * 12) < 1e-6
    b2 = pp2.getParentGeoFeatureGroup()
    assert b2 is not body
    log("new Body placement", b2.Placement, "boss placement", cyl.Placement)
    assert b2.Placement.isSame(cyl.Placement, 1e-9)
    assert cyl.ViewObject.Visibility is False

    log("\n=== IsActive(): B-spline face is refused ===")
    loft = doc.addObject("Part::Feature", "Loft")
    loft.Shape = Part.makeLoft([Part.Wire(Part.makeCircle(3, V(0, -30, 0))),
                                Part.Wire(Part.Ellipse(V(0, -30, 8), 4, 2).toShape())], True)
    doc.recompute()
    Gui.Selection.clearSelection()
    Gui.Selection.addSelection(doc.Name, loft.Name, face_name(loft, Part.BSplineSurface))
    active = Gui.isCommandActive("Freehand_PushPull")
    log("IsActive() on B-spline:", active, "(expect False)")
    assert active is False
    loft.ViewObject.Visibility = False
    Gui.Selection.clearSelection()

    # The AppImage under QT_QPA_PLATFORM=offscreen (the CI setup) has no GL
    # context, and the view calls below then throw a C++ exception that
    # Python's except never sees and that skips the finally/os._exit too,
    # so the process sits in the event loop until it segfaults (measured
    # 2026-11-29). The screenshot is for local xvfb runs only.
    if os.environ.get("QT_QPA_PLATFORM") == "offscreen":
        log("screenshot skipped: offscreen platform")
    else:
        view = Gui.ActiveDocument.ActiveView
        view.viewIsometric()
        view.fitAll()
        Gui.updateGui()
        png = os.path.join(HERE, "gui_curved_screenshot.png")
        view.saveImage(png, 1400, 1000, "White")
        log("screenshot:", png)

    log("\n=== Up to on round faces: pick a point or anything coaxial ===")
    from freehand.taskpanel import active_panel
    from freehand.placement import global_placement
    doc2 = App.newDocument("UpToCurved")
    Gui.ActiveDocument = Gui.getDocument(doc2.Name)

    def marker(name, p):
        m = doc2.addObject("Part::Vertex", name)
        m.X, m.Y, m.Z = p.x, p.y, p.z
        return m

    def start(obj, cls):
        doc2.recompute()
        Gui.Selection.clearSelection()
        Gui.Selection.addSelection(doc2.Name, obj.Name, face_name(obj, cls))
        Gui.runCommand("Freehand_PushPull")
        assert active_panel() is not None
        return doc2.ActiveObject if doc2.ActiveObject.Name.startswith("PushPull") else None

    def on_surface(pp, cls, p):
        """Distance from global point p to the nearest face of type cls of
        pp's result (0 when the moved face passes through p)."""
        pl = global_placement(pp.getParentGeoFeatureGroup())
        q = Part.Vertex(pl.inverse().multVec(p))
        shape = pp.Shape
        return min(f.distToShape(q)[0] for f in shape.Faces if isinstance(f.Surface, cls))

    # Boss: a loose cylinder, placed and tilted 30 degrees about X; marker 7
    # from the axis, so the radius goes 4 -> 7 (push +3).
    boss = doc2.addObject("Part::Cylinder", "Boss")
    boss.Radius, boss.Height = 4, 10
    boss.Placement = App.Placement(V(5, 5, 0), App.Rotation(V(1, 0, 0), 30))
    doc2.recompute()
    boss = pd.as_shape(boss)
    ax = boss.Placement.Rotation.multVec(V(0, 0, 1))
    side = boss.Placement.Rotation.multVec(V(1, 0, 0))
    pt = boss.Placement.Base + ax * 5 + side * 7
    marker("BossMark", pt)
    pp = start(boss, Part.Cylinder)
    pd.pick(doc2.Name, "BossMark", "Vertex1")
    log("boss r4, picked a point 7 from the axis: Distance", pp.Distance.Value,
        "info:", pd.panel().pick_info.text())
    assert abs(pp.Distance.Value - 3) < 1e-6
    pd.press_ok()
    s_ = pp.Shape
    assert abs(s_.Volume - PI * 49 * 10) < 1e-6, s_.Volume
    assert on_surface(pp, Part.Cylinder, pt) < 1e-6

    # Hole: a 30x30x8 plate minus an r4 cylinder at (15,15); widen it to a
    # coaxial r6 circle (pull -2), then to a coaxial r5 cylinder face (-1).
    blank = doc2.addObject("Part::Box", "Blank")
    blank.Length = blank.Width = 30
    blank.Height = 8
    tool = doc2.addObject("Part::Cylinder", "Tool")
    tool.Radius, tool.Height = 4, 8
    tool.Placement.Base = V(15, 15, 0)
    plate = doc2.addObject("Part::Cut", "Plate")
    plate.Base, plate.Tool = blank, tool
    ring = doc2.addObject("Part::Circle", "Ring")
    ring.Radius = 6
    ring.Placement.Base = V(15, 15, 20)
    sleeve = doc2.addObject("Part::Cylinder", "Sleeve")
    sleeve.Radius, sleeve.Height = 5, 4
    sleeve.Placement.Base = V(15, 15, 30)
    pp = start(plate, Part.Cylinder)
    pd.pick(doc2.Name, "Ring", "Edge1")
    log("hole r4, picked a coaxial r6 circle: Distance", pp.Distance.Value)
    assert abs(pp.Distance.Value + 2) < 1e-6
    assert abs(pp.Shape.Volume - (30 * 30 * 8 - PI * 36 * 8)) < 1e-6
    pd.pick(doc2.Name, "Sleeve", face_name(sleeve, Part.Cylinder))
    log("picked a coaxial r5 cylinder face: Distance", pp.Distance.Value)
    assert abs(pp.Distance.Value + 1) < 1e-6
    pd.pick(doc2.Name, "Sleeve", face_name(sleeve, Part.Plane))
    info = pd.panel().pick_info.text()
    log("picked a flat face:", repr(info), "Distance", pp.Distance.Value)
    assert "not coaxial" in info and abs(pp.Distance.Value + 1) < 1e-6
    pd.press_ok()
    assert abs(pp.Shape.Volume - (30 * 30 * 8 - PI * 25 * 8)) < 1e-6

    # Cone r 5 -> 2 over 6: a point at radius 6, height 3 (outside it).
    cone = doc2.addObject("Part::Cone", "Cone")
    cone.Radius1, cone.Radius2, cone.Height = 5, 2, 6
    cone.Placement.Base = V(-30, 0, 0)
    doc2.recompute()
    cone = pd.as_shape(cone)   # the Body path; primitives: gui_primitive_test.py
    pt = V(-30 + 6, 0, 3)
    marker("ConeMark", pt)
    pp = start(cone, Part.Cone)
    pd.pick(doc2.Name, "ConeMark", "Vertex1")
    alpha = math.atan2(3, 6)
    exp = (6 - 3.5) * math.cos(alpha)  # normal distance from the r=3.5 point
    log("cone, picked a point: Distance", pp.Distance.Value, "expect", exp)
    assert abs(pp.Distance.Value - exp) < 1e-6
    pd.press_ok()
    assert on_surface(pp, Part.Cone, pt) < 1e-6

    # Sphere r5, point 8 from the centre: push +3.
    sph = doc2.addObject("Part::Sphere", "Ball")
    sph.Radius = 5
    sph.Placement.Base = V(0, -40, 0)
    doc2.recompute()
    sph = pd.as_shape(sph)
    marker("BallMark", V(0, -40, 0) + V(1, 2, 2).normalize() * 8)
    pp = start(sph, Part.Sphere)
    pd.pick(doc2.Name, "BallMark", "Vertex1")
    log("sphere r5, picked a point 8 out: Distance", pp.Distance.Value)
    assert abs(pp.Distance.Value - 3) < 1e-6
    pd.press_ok()
    assert abs(pp.Shape.Volume - 4 / 3 * PI * 512) < 1e-6

    # Torus R10 r2, point 3 from the tube centre: tube radius 2 -> 3.
    tor = doc2.addObject("Part::Torus", "Ring2")
    tor.Radius1, tor.Radius2 = 10, 2
    tor.Placement.Base = V(0, 40, 0)
    doc2.recompute()
    tor = pd.as_shape(tor)
    marker("TorMark", V(10, 40, 3))
    pp = start(tor, Part.Toroid)
    pd.pick(doc2.Name, "TorMark", "Vertex1")
    log("torus tube r2, picked a point 3 from the tube centre: Distance", pp.Distance.Value)
    assert abs(pp.Distance.Value - 1) < 1e-6
    pd.press_ok()
    assert abs(pp.Shape.Volume - 2 * PI ** 2 * 10 * 9) < 1e-6

    log("\nAll assertions passed.")
except Exception:
    log(traceback.format_exc())
finally:
    out.close()
    os._exit(0)
