import FreeCAD as App
import os
print('UserAppData:', App.getUserAppDataDir())
modpath = os.path.join(App.getUserAppDataDir(), 'Mod')
print('Mod path:', modpath, 'exists:', os.path.isdir(modpath))
print('contents:', os.listdir(modpath) if os.path.isdir(modpath) else None)
initgui = os.path.join(modpath, 'PushPull', 'InitGui.py')
print('InitGui.py exists:', os.path.isfile(initgui))
print('resolved realpath:', os.path.realpath(os.path.join(modpath, 'PushPull')))
try:
    import FreeCADGui
    print('FreeCADGui imported OK, has addWorkbench:', hasattr(FreeCADGui, 'addWorkbench'))
except Exception as e:
    print('FreeCADGui import failed:', e)
