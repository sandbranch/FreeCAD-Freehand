"""Initialization of the Freehand workbench (graphical interface)."""

import os

import FreeCAD
import FreeCADGui


class FreehandWorkbench(FreeCADGui.Workbench):
    """The Freehand workbench definition."""

    def __init__(self):
        __dirname__ = os.path.dirname(__file__)
        self.__class__.Icon = os.path.join(__dirname__, "Resources", "icons", "FreehandWorkbench.svg")
        self.__class__.MenuText = "Freehand"
        self.__class__.ToolTip = "Freehand manipulation of solids, writing real PartDesign features"

    def Initialize(self):
        from freehand import commands  # noqa: F401 - registers commands with FreeCADGui

        self.command_list = ["Freehand_PushPull"]
        self.appendToolbar("Freehand", self.command_list)
        self.appendMenu("Freehand", self.command_list)

    def Activated(self):
        pass

    def Deactivated(self):
        pass

    def GetClassName(self):
        return "Gui::PythonWorkbench"


FreeCADGui.addWorkbench(FreehandWorkbench())
