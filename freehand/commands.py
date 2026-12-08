"""GUI commands for the Freehand workbench."""

import os

import FreeCAD
import FreeCADGui
import Part

from freehand.curved import is_supported_curved
from freehand.feature import make_push_pull

# Distance the task panel opens with for a new Push/Pull, in mm.
DEFAULT_DISTANCE = 5.0

_ICON_DIR = os.path.join(os.path.dirname(os.path.dirname(__file__)), "Resources", "icons")


class PushPullFaceCommand:
    def GetResources(self):
        return {
            "Pixmap": os.path.join(_ICON_DIR, "PushPull.svg"),
            "MenuText": "Push/Pull Face",
            "ToolTip": "Select a planar face, or a cylindrical, conical, spherical or "
                       "toroidal face, then push (add material) or pull (remove material)",
        }

    def IsActive(self):
        # One task dialog at a time: not while a Push/Pull (or any other
        # task panel) is open.
        if FreeCADGui.Control.activeDialog():
            return False
        sel = FreeCADGui.Selection.getSelectionEx()
        if len(sel) != 1 or len(sel[0].SubElementNames) != 1:
            return False
        sub_name = sel[0].SubElementNames[0]
        if not sub_name.startswith("Face"):
            return False
        face = sel[0].SubObjects[0]
        if not isinstance(face, Part.Face):
            return False
        return isinstance(face.Surface, Part.Plane) or is_supported_curved(face)

    def Activated(self):
        sel = FreeCADGui.Selection.getSelectionEx()[0]
        base_feature = sel.Object
        face = sel.SubObjects[0]
        doc = base_feature.Document

        # One undo step for the whole create session, including wrapping a
        # loose solid into a new Body. The task panel commits it on OK and
        # aborts it on Cancel (freehand/taskpanel.py).
        doc.openTransaction("Push/Pull")
        try:
            obj = make_push_pull(doc, base_feature, face, DEFAULT_DISTANCE)
            doc.recompute()
        except ValueError as e:
            doc.abortTransaction()
            FreeCAD.Console.PrintError(f"Push/Pull: {e}\n")
            return
        FreeCADGui.Selection.clearSelection()
        obj.ViewObject.Proxy.is_new = True
        FreeCADGui.ActiveDocument.setEdit(obj, 0)


FreeCADGui.addCommand("Freehand_PushPull", PushPullFaceCommand())
