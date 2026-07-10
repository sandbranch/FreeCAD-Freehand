import FreeCAD as App
print("UserAppData:", App.getUserAppDataDir())
print("UserMacro:", App.getUserMacroDir())
import os
mod = os.path.join(App.getUserAppDataDir(), "Mod")
print("Mod dir:", mod, "exists:", os.path.isdir(mod))
