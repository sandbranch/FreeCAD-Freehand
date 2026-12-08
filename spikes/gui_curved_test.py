"""GUI regression test for curved-face push-pull through the real command
(CLAUDE.md Spike 6): IsActive() accepts cylindrical faces and refuses a
B-spline face, Activated() widens a Pocket-made hole in a PartDesign Body
that has a non-identity Placement (selected faces must be read in the right
frame), and pushes a loose placed cylinder (auto-wrap into a new Body).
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

    log("\nAll assertions passed.")
except Exception:
    log(traceback.format_exc())
finally:
    out.close()
    os._exit(0)
