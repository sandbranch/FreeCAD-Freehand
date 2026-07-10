"""Initialization of the PushPull workbench (graphical interface)."""

import os

import FreeCAD
import FreeCADGui


class PushPullWorkbench(FreeCADGui.Workbench):
    """The PushPull workbench definition."""

    def __init__(self):
        __dirname__ = os.path.dirname(__file__)
        self.__class__.Icon = os.path.join(__dirname__, "Resources", "icons", "PushPullWorkbench.svg")
        self.__class__.MenuText = "PushPull"
        self.__class__.ToolTip = "Push and pull faces to model directly, on any solid"

    def Initialize(self):
        from pushpull import commands  # noqa: F401 - registers commands with FreeCADGui

        self.command_list = ["PushPull_PushPullFace"]
        self.appendToolbar("PushPull", self.command_list)
        self.appendMenu("PushPull", self.command_list)

    def Activated(self):
        pass

    def Deactivated(self):
        pass

    def GetClassName(self):
        return "Gui::PythonWorkbench"


FreeCADGui.addWorkbench(PushPullWorkbench())
