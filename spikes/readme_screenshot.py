"""Regenerates docs/images/push-pull-drag.png, the README screenshot: a
Push/Pull drag in progress, snapped to a corner, with the distance shown
next to the cursor. Run under Xvfb like gui_drag_test.py:

    xvfb-run -a -s "-screen 0 1600x1200x24" env QT_QPA_PLATFORM=xcb \
        freecad spikes/readme_screenshot.py
"""
import os, sys, traceback
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, os.path.dirname(HERE)); sys.path.insert(0, HERE)
out = open(os.path.join(HERE, "readme_screenshot_out.txt"), "w")
def log(*a): out.write(" ".join(str(x) for x in a) + "\n"); out.flush()
try:
    import FreeCAD as App, FreeCADGui as Gui
    import InitGui; Gui.activateWorkbench("FreehandWorkbench")
    import panel_driver as pd
    from PySide import QtGui
    from freehand import distancebox
    from freehand.tool import active_tool
    V = App.Vector
    def pump(n=10):
        for _ in range(n): QtGui.QApplication.processEvents()
    mw = Gui.getMainWindow(); mw.move(0, 0); mw.resize(1280, 800); mw.show(); pump()
    doc = App.newDocument("Playground"); Gui.ActiveDocument = Gui.getDocument(doc.Name)
    def box(name, l, w, h, at, col):
        b = doc.addObject("Part::Box", name); b.Length, b.Width, b.Height = l, w, h; b.Placement.Base = at
        b.ViewObject.ShapeColor = col; return b
    box("Floor", 80, 50, 2, V(-10, -10, -2), (0.85, 0.85, 0.82))
    box("Block", 20, 15, 10, V(0, 0, 0), (0.36, 0.61, 0.94))
    box("Tower", 10, 10, 30, V(30, 25, 0), (0.95, 0.65, 0.3))
    S = box("Slab", 25, 20, 4, V(40, 0, 0), (0.45, 0.75, 0.45))
    c = doc.addObject("Part::Cylinder", "Post"); c.Radius, c.Height = 4, 18; c.Placement.Base = V(10, 30, 0)
    c.ViewObject.ShapeColor = (0.8, 0.4, 0.45)
    doc.recompute()
    distancebox.save_grid(True, 1.0)
    v = Gui.ActiveDocument.ActiveView; v.setAnimationEnabled(False)
    pump(30); v.viewIsometric(); v.fitAll(); pump(30)
    Gui.runCommand("Freehand_PushPull"); t = active_tool(); pump()
    vp = v.getPointOnViewport
    t.mouse_down(vp(V(55, 10, 4)))
    corner = vp(V(20, 0, 10))
    for f in (0.3, 0.6, 1.0):
        a = vp(V(55, 10, 4)); t.mouse_move((a[0] + (corner[0] - a[0]) * f, a[1] + (corner[1] - a[1]) * f)); pump(5)
    t.mouse_move((corner[0] + 3, corner[1] - 2)); pump(10)
    log("slab height", S.Height.Value, "|", t.panel.info.text(), "| readout", repr(t.readout.text()))
    mw.grab().save(os.path.join(os.path.dirname(HERE), "docs", "images", "push-pull-drag.png"))
    log("saved")
except Exception: log(traceback.format_exc())
out.close(); os._exit(0)
