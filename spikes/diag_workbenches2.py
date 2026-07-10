import FreeCAD as App
import FreeCADGui as Gui
import os, sys

print("=== additional module paths ===")
print("AdditionalModulePaths:", App.__unbound_pathenv__ if hasattr(App, '__unbound_pathenv__') else 'n/a')
try:
    print("ParamGet ModPath:", App.ParamGet("System parameter:Modules").GetString("ModDir", "n/a"))
except Exception as e:
    print("param error:", e)

modpath = os.path.join(App.getUserAppDataDir(), "Mod")
print("Expected Mod dir:", modpath)
print("PushPull dir listing:", os.listdir(os.path.join(modpath, "PushPull")))
print("Is dir a symlink?", os.path.islink(os.path.join(modpath, "PushPull")))

print("=== sys.path entries containing 'Mod' or 'PushPull' ===")
for p in sys.path:
    if "Mod" in p or "PushPull" in p:
        print(" ", p)

print("=== manual import attempt ===")
try:
    sys.path.insert(0, os.path.join(modpath, "PushPull"))
    import InitGui as pushpull_initgui  # will re-run addWorkbench, harmless if repeated
    print("Manual InitGui import: OK")
except Exception as e:
    import traceback
    print("Manual InitGui import FAILED:")
    traceback.print_exc()

print("=== after manual import, workbenches ===")
print(sorted(Gui.listWorkbenches().keys()))
