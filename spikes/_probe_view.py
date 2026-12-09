import os, sys, traceback
out = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "_probe_view_out.txt"), "w")
def log(*a): out.write(" ".join(str(x) for x in a) + "\n"); out.flush()
try:
    import FreeCAD as App, FreeCADGui as Gui
    from PySide import QtGui
    mw = Gui.getMainWindow(); mw.resize(1200, 900); mw.show()
    for _ in range(20): QtGui.QApplication.processEvents()
    doc = App.newDocument("P"); Gui.ActiveDocument = Gui.getDocument(doc.Name)
    b = doc.addObject("Part::Box", "Box"); b.Length = b.Width = b.Height = 10
    body = doc.addObject("PartDesign::Body", "Body"); body.Placement.Base = App.Vector(30, 0, 0)
    pad_box = body.newObject("PartDesign::AdditiveBox", "AB")
    doc.recompute()
    v = Gui.ActiveDocument.ActiveView
    v.viewIsometric(); v.fitAll()
    for _ in range(20): QtGui.QApplication.processEvents()
    log("size", v.getSize())
    for name in ("getPointOnViewport", "getPointOnScreen", "getPoint", "getObjectInfo", "addEventCallbackPivy", "getCameraNode", "getViewer"):
        log(name, hasattr(v, name))
    top = App.Vector(5, 5, 10)
    sp = v.getPointOnViewport(top)
    log("top centre on viewport", sp)
    info = v.getObjectInfo((int(sp[0]), int(sp[1])))
    log("objectinfo at it", info)
    sp2 = v.getPointOnViewport(App.Vector(35, 5, 10))
    log("body top on viewport", sp2, v.getObjectInfo((int(sp2[0]), int(sp2[1]))))
    log("getPoint back", v.getPoint(int(sp[0]), int(sp[1])))
    from pivy import coin
    log("pivy ok", coin.SoMouseButtonEvent.getClassTypeId().getName())
    cam = v.getCameraNode(); log("camera", cam.getTypeId().getName())
    log("view dir", v.getViewDirection())
except Exception:
    log(traceback.format_exc())
out.close(); os._exit(0)
