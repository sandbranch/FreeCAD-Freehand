try:
    import PySide6
    print("PySide6 available", PySide6.__version__)
except ImportError as e:
    print("no PySide6:", e)
try:
    import PySide2
    print("PySide2 available")
except ImportError as e:
    print("no PySide2:", e)
try:
    from PySide import QtGui
    print("PySide (FreeCAD alias) works, QInputDialog:", QtGui.QInputDialog)
except ImportError as e:
    print("no PySide alias:", e)
