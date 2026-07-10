import FreeCAD as App
import FreeCADGui as Gui
wbs = Gui.listWorkbenches()
print("Workbenches found:", sorted(wbs.keys()))
print("PushPull present:", "PushPull" in wbs)
