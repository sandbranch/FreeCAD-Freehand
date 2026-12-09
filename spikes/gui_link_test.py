"""GUI test: Push/Pull through App::Link copies (freehand/feature.py
push_pull_clicked). A click on a Link pushes what it points to, so every
copy follows: a linked Body gets the feature; any other linked solid is
wrapped into a Body and every Link to it is pointed at that Body. Up to,
snapping and "drag the same face again" measure from the copy clicked.
Needs a real OpenGL view for the drags, so run it like gui_drag_test.py:

    xvfb-run -a -s "-screen 0 1600x1200x24" env QT_QPA_PLATFORM=xcb \\
        freecad spikes/gui_link_test.py

Writes gui_link_test_out.txt next to this file, ending in
"All assertions passed." only if every check ran clean.
"""

import os
import sys
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)
out = open(os.path.join(HERE, "gui_link_test_out.txt"), "w")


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

    doc = App.newDocument("LinkTest")
    Gui.ActiveDocument = Gui.getDocument(doc.Name)
    view = Gui.ActiveDocument.ActiveView
    try:
        view.setAnimationEnabled(False)
    except Exception:
        pass
    doc.UndoMode = 1

    # Three originals that aren't basic shapes, each with two Link copies:
    # one turned on its side (its local top faces global -y), one upright.
    solid = doc.addObject("Part::Feature", "Solid")
    solid.Shape = Part.makeBox(10, 6, 4)
    body = doc.addObject("PartDesign::Body", "Body")
    add = body.newObject("PartDesign::AdditiveBox", "Add")
    add.Length, add.Width, add.Height = 10, 6, 4
    body.Placement.Base = V(0, 40, 0)
    a = doc.addObject("Part::Box", "A")
    a.Length, a.Width, a.Height = 10, 6, 4
    a.Placement.Base = V(0, 80, 0)
    hole = doc.addObject("Part::Cylinder", "Hole")
    hole.Radius, hole.Height = 1, 4
    hole.Placement.Base = V(5, 83, 0)
    cut = doc.addObject("Part::Cut", "Cut")
    cut.Base, cut.Tool = a, hole
    doc.recompute()
    side = App.Rotation(V(1, 0, 0), 90)
    cases = []
    for i, src in enumerate((solid, body, cut)):
        l1 = doc.addObject("App::Link", "Link" + src.Name)
        l1.LinkedObject = src
        l1.Placement = App.Placement(V(60, 40 * i, 0), side)
        l2 = doc.addObject("App::Link", "Copy" + src.Name)
        l2.LinkedObject = src
        l2.Placement = App.Placement(V(120, 40 * i, 10), App.Rotation())
        cases.append((src, l1, l2))
    doc.recompute()

    def size_up(link):
        """The copy's extent along its own local z (global y for the copy
        on its side, global z for the upright one)."""
        bb = link.getSubObject("").BoundBox
        return round(bb.YLength if link.Name.startswith("Link") else bb.ZLength, 6)

    def side_face(link):
        sh = link.getSubObject("")
        name = [f"Face{i + 1}" for i, f in enumerate(sh.Faces) if f.normalAt(0, 0).y < -0.99][0]
        f = sh.getElement(name)
        return name, f.CenterOfMass, f.normalAt(0, 0)

    log("=== select first, through a Link: the original changes, every copy follows ===")
    for src, l1, l2 in cases:
        before = set(o.Name for o in doc.Objects)
        face, c0, n = side_face(l1)
        Gui.Selection.clearSelection()
        Gui.Selection.addSelection(doc.Name, l1.Name, face)
        Gui.runCommand("Freehand_PushPull")
        panel = pd.active_panel()
        mark = doc.addObject("Part::Vertex", "Mark" + src.Name)
        mp = c0 + n * 7
        mark.X, mark.Y, mark.Z = mp.x, mp.y, mp.z
        doc.recompute()
        pd.pick(doc.Name, mark.Name, "Vertex1")
        upto = panel.obj.Distance.Value
        pd.type_distance(3.0)
        pd.press_ok()
        doc.recompute()
        new = set(o.Name for o in doc.Objects) - before
        pushed = [f for f in l1.getSubObject("").Faces if f.normalAt(0, 0).dot(n) > 0.99]
        log(src.TypeId, "| Up to 7 out from the clicked copy:", upto, "| sizes", size_up(l1), size_up(l2),
            "| links ->", l1.LinkedObject.Name, l2.LinkedObject.Name, "| new", sorted(
                x for x in new if x.startswith(("Body", "PushPull", "BaseFeature"))))
        assert close(upto, 7), "Up to measures from the clicked copy"
        assert size_up(l1) == 7 and size_up(l2) == 7, "both copies follow"
        assert len(pushed) == 1 and close((pushed[0].CenterOfMass - c0).dot(n), 3)
        assert l1.ViewObject.Visibility and l2.ViewObject.Visibility
        if src is body:
            assert {x for x in new if not x.startswith("Mark")} == {"PushPull001"}, new
            assert l1.LinkedObject is body and body.Tip.Name.startswith("PushPull")
        else:
            nb = l1.LinkedObject
            assert nb.TypeId == "PartDesign::Body" and nb.Name in new and l2.LinkedObject is nb
            assert src.ViewObject.Visibility is False and nb.ViewObject.Visibility is True
            assert nb.BaseFeature is src, "the Body wraps the original, not the Link"

    log("\n=== undo and redo put the Links back and forth ===")
    src, l1, l2 = cases[2]          # the newest push: the Cut
    nb = l1.LinkedObject
    doc.undo()
    doc.recompute()
    log("after undo: links ->", l1.LinkedObject.Name, l2.LinkedObject.Name, "sizes", size_up(l1), size_up(l2))
    assert l1.LinkedObject is src and l2.LinkedObject is src and size_up(l1) == 4
    assert src.ViewObject.Visibility is True
    doc.redo()
    doc.recompute()
    assert l1.LinkedObject.Name == nb.Name and size_up(l1) == 7

    log("\n=== drag through a Link copy: same feature continues, both copies follow ===")
    src, l1, l2 = cases[1]          # the Body case: Tip is the PushPull made above
    view.viewIsometric()
    view.fitAll()
    pump(30)
    vp = view.getPointOnViewport
    Gui.Selection.clearSelection()
    Gui.runCommand("Freehand_PushPull")
    tool = active_tool()
    face, c0, n = side_face(l1)
    # The upright copy's top: drag it up 2 mm (it already shows the +3 push).
    top = l2.getSubObject("")
    tname = [f"Face{i + 1}" for i, f in enumerate(top.Faces) if f.normalAt(0, 0).z > 0.99][0]
    tc = top.getElement(tname).CenterOfMass
    features = [o.Name for o in doc.Objects if o.Name.startswith("PushPull")]
    p, q = tc, tc + V(0, 0, 2)
    tool.mouse_down(vp(p))
    tool.mouse_move(vp((p + q) * 0.5))
    pump(3)
    tool.mouse_move(vp(q))
    pump(3)
    tool.mouse_up(vp(q))
    pump()
    log("copy sizes", size_up(l1), size_up(l2), "| Tip", body.Tip.Name, body.Tip.Distance.Value,
        "| message:", tool.panel.info.text())
    assert [o.Name for o in doc.Objects if o.Name.startswith("PushPull")] == features, \
        "continues the newest Push/Pull instead of adding one"
    assert abs(body.Tip.Distance.Value - 5) < 0.3 and abs(size_up(l1) - 9) < 0.3
    assert size_up(l1) == size_up(l2)

    log("\n=== snapping on a copy measures from that copy ===")
    # Drag the upright copy's top onto a tall marker box's corner beside it.
    tower = doc.addObject("Part::Box", "Tower")
    tower.Length = tower.Width = 3
    tower.Height = 25
    tower.Placement.Base = V(135, 40, 0)
    doc.recompute()
    view.fitAll()
    pump(30)
    vp = view.getPointOnViewport
    top = l2.getSubObject("")
    tc = top.getElement(tname).CenterOfMass
    corner = [v.Point for v in tower.Shape.Vertexes if v.Point.z > 24 and v.Point.x < 136 and v.Point.y < 41][0]
    tool.mouse_down(vp(tc))
    tool.mouse_move(vp(tc + V(0, 0, 3)))
    pump(3)
    cp = vp(corner)
    tool.mouse_move((cp[0] + 2, cp[1] - 2))
    pump(5)
    tool.mouse_up((cp[0] + 2, cp[1] - 2))
    pump()
    top_z = l2.getSubObject("").BoundBox.ZMax
    log("copy top now at z", top_z, "| message:", tool.panel.info.text())
    assert close(top_z, 25), "the clicked copy's top lands flush with the corner"
    assert "flush with Tower" in tool.panel.info.text()
    tool.escape()
    pump()

    log("\n=== Links in containers, LinkTransform, arrays, another document ===")
    import tempfile
    tmp = tempfile.mkdtemp()

    def push_through(d, top, sub, copies):
        """Select-first push of 3 mm with an Up to 7 out first. Returns
        (up_to, clicked face offset, [copy volumes before], [after],
        [after undo])."""
        sh = top.getSubObject(sub)
        n, c0 = sh.normalAt(0, 0), sh.CenterOfMass
        vols = lambda: [round(t.getSubObject(p).Volume, 6) for t, p in copies]  # noqa: E731
        v0 = vols()
        mark = d.addObject("Part::Vertex", "Mark")
        mp = c0 + n * 7
        mark.X, mark.Y, mark.Z = mp.x, mp.y, mp.z
        d.recompute()
        Gui.Selection.clearSelection()
        Gui.Selection.addSelection(d.Name, top.Name, sub)
        Gui.runCommand("Freehand_PushPull")
        panel = pd.active_panel()
        if panel is None:
            return None, None, v0, vols(), None
        pd.pick(d.Name, mark.Name, "Vertex1")
        up_to = panel.obj.Distance.Value
        pd.type_distance(3.0)
        pd.press_ok()
        d.recompute()
        prefix = sub.rsplit(".", 1)[0] + "." if "." in sub else ""
        moved = [(f.CenterOfMass - c0).dot(n) for f in top.getSubObject(prefix).Faces
                 if f.normalAt(0, 0).dot(n) > 0.99]
        v1 = vols()
        d.undo()
        d.recompute()
        return up_to, moved, v0, v1, vols()

    def up_face(top, prefix, target):
        up = App.GeoFeature.getGlobalPlacementOf(target, top, prefix + "Face1").Rotation.multVec(V(0, 0, 1)) \
            if not getattr(target, "LinkTransform", False) else None
        sh = top.getSubObject(prefix)
        return prefix + [f"Face{i + 1}" for i, f in enumerate(sh.Faces)
                         if f.normalAt(0, 0).dot(up) > 0.99][0]

    d = App.newDocument("Containers")
    d.UndoMode = 1
    src_part = d.addObject("App::Part", "SrcPart")
    src_part.Placement = App.Placement(V(0, 0, 50), App.Rotation(V(0, 0, 1), 30))
    s1 = d.addObject("Part::Feature", "Solid")
    s1.Shape = Part.makeBox(10, 6, 4)
    src_part.addObject(s1)
    b1 = d.addObject("PartDesign::Body", "Body")
    src_part.addObject(b1)
    ab = b1.newObject("PartDesign::AdditiveBox", "Add")
    ab.Length, ab.Width, ab.Height = 10, 6, 4
    b1.Placement.Base = V(0, 20, 0)
    holder = d.addObject("App::Part", "Holder")
    holder.Placement = App.Placement(V(100, 0, 0), App.Rotation(V(0, 1, 0), 45))
    for name, target, at in (("LinkSolid", s1, V(0, 0, 0)), ("LinkBody", b1, V(0, 30, 0))):
        lk = d.addObject("App::Link", name)
        lk.LinkedObject = target
        lk.Placement = App.Placement(at, App.Rotation(V(1, 0, 0), 90))
        holder.addObject(lk)
    d.recompute()
    for name, target, copies in (("LinkSolid", s1, [(holder, "LinkSolid.")]),
                                 ("LinkBody", b1, [(holder, "LinkBody."), (src_part, "Body.")])):
        r = push_through(d, holder, up_face(holder, name + ".", target), copies)
        log("in a rotated App::Part, Link to", target.TypeId, "->", r)
        assert close(r[0], 7) and len(r[1]) == 1 and close(r[1][0], 3)
        assert all(close(b - a, 180) for a, b in zip(r[2], r[3])) and r[4] == r[2]

    d2 = App.newDocument("Transform")
    d2.UndoMode = 1
    s2 = d2.addObject("Part::Feature", "Solid")
    s2.Shape = Part.makeBox(10, 6, 4)
    s2.Placement = App.Placement(V(5, 5, 5), App.Rotation(V(0, 0, 1), 20))
    lt = d2.addObject("App::Link", "LinkT")
    lt.LinkedObject = s2
    lt.LinkTransform = True
    lt.Placement = App.Placement(V(50, 0, 0), App.Rotation(V(1, 0, 0), 90))
    d2.recompute()
    up = lt.getSubObject(".", retType=3).Rotation.multVec(V(0, 0, 1))
    f2 = [f"Face{i + 1}" for i, f in enumerate(lt.getSubObject("").Faces) if f.normalAt(0, 0).dot(up) > 0.99][0]
    r = push_through(d2, lt, f2, [(lt, "")])
    log("LinkTransform on ->", r)
    assert close(r[0], 7), "getGlobalPlacementOf ignores LinkTransform: measured 12 here"
    assert len(r[1]) == 1 and close(r[1][0], 3) and close(r[3][0] - r[2][0], 180) and r[4] == r[2]

    d3 = App.newDocument("Array")
    d3.UndoMode = 1
    s3 = d3.addObject("Part::Feature", "Solid")
    s3.Shape = Part.makeBox(10, 6, 4)
    arr = d3.addObject("App::Link", "Arr")
    arr.LinkedObject = s3
    arr.ElementCount = 3
    d3.recompute()
    for i, e in enumerate(arr.ElementList):
        e.Placement = App.Placement(V(0, 20 * i, 0), App.Rotation(V(1, 0, 0), 90 * i))
    d3.recompute()
    el = arr.ElementList[1]
    up = arr.getSubObject(el.Name + ".", retType=3).Rotation.multVec(V(0, 0, 1))
    f3 = el.Name + "." + [f"Face{i + 1}" for i, f in enumerate(arr.getSubObject(el.Name + ".").Faces)
                          if f.normalAt(0, 0).dot(up) > 0.99][0]
    r = push_through(d3, arr, f3, [(arr, e.Name + ".") for e in arr.ElementList])
    log("Link array, element 1 ->", r)
    assert close(r[0], 7) and len(r[1]) == 1 and close(r[1][0], 3)
    assert all(close(b - a, 180) for a, b in zip(r[2], r[3])), "every element follows"
    assert r[4] == r[2]

    lib = App.newDocument("Library")
    ls = lib.addObject("Part::Feature", "Solid")
    ls.Shape = Part.makeBox(10, 6, 4)
    lbox = lib.addObject("Part::Box", "LibBox")
    lib.recompute()
    lib.saveAs(os.path.join(tmp, "Library.FCStd"))
    d4 = App.newDocument("UsesLibrary")
    d4.saveAs(os.path.join(tmp, "UsesLibrary.FCStd"))
    d4.UndoMode = 1
    Gui.ActiveDocument = Gui.getDocument(d4.Name)
    for name, target in (("LinkX", ls), ("LinkBox", lbox)):
        lk = d4.addObject("App::Link", name)
        lk.LinkedObject = target
        lk.Placement.Base = V(0, 40 if name == "LinkBox" else 0, 0)
        d4.recompute()
        f4 = [f"Face{i + 1}" for i, f in enumerate(lk.getSubObject("").Faces) if f.normalAt(0, 0).z > 0.99][0]
        lib_before = [o.Name for o in lib.Objects]
        r = push_through(d4, lk, f4, [(lk, "")])
        log("Link into another document,", target.TypeId, "->", r, "| status bar:",
            Gui.getMainWindow().statusBar().currentMessage())
        assert r[0] is None, "refused: no panel"
        assert [o.Name for o in lib.Objects] == lib_before and r[3] == r[2]
        assert "another document" in Gui.getMainWindow().statusBar().currentMessage()

    log("\nAll assertions passed.")
except Exception:
    log(traceback.format_exc())
finally:
    out.close()
    os._exit(0)
