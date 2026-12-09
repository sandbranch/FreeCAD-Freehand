"""Initialization of the Freehand workbench (graphical interface)."""

import FreeCADGui


class FreehandWorkbench(FreeCADGui.Workbench):
    """The Freehand workbench definition."""

    def __init__(self):
        # Everything this needs is imported here, inside the method. FreeCAD
        # runs an add-on's InitGui.py from Mod/ without defining __file__,
        # and with separate globals and locals, so neither __file__ nor a
        # name imported or defined at module level is visible here (both
        # measured on 26.3 as startup errors that kept the workbench from
        # loading). The add-on folder is on sys.path, so the package knows
        # where it is.
        import os
        import freehand
        addon = os.path.dirname(os.path.dirname(os.path.abspath(freehand.__file__)))
        self.__class__.Icon = os.path.join(addon, "Resources", "icons", "FreehandWorkbench.svg")
        self.__class__.MenuText = "Freehand"
        self.__class__.ToolTip = "Freehand manipulation of solids, writing real PartDesign features"

    def Initialize(self):
        from freehand import commands  # noqa: F401 - registers commands with FreeCADGui

        self.command_list = ["Freehand_PushPull", "Freehand_Move"]
        self.appendToolbar("Freehand", self.command_list)
        self.appendMenu("Freehand", self.command_list)

    def Activated(self):
        pass

    def Deactivated(self):
        pass

    def GetClassName(self):
        return "Gui::PythonWorkbench"


FreeCADGui.addWorkbench(FreehandWorkbench())
