"""GUI commands for the PushPull workbench."""

import os

import FreeCAD
import FreeCADGui
import Part
from PySide import QtGui

from pushpull.curved import is_supported_curved
from pushpull.feature import make_push_pull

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

        distance, ok = QtGui.QInputDialog.getDouble(
            FreeCADGui.getMainWindow(),
            "Push/Pull Face",
            "Distance (positive pushes, negative pulls):",
            5.0, -100000.0, 100000.0, 2,
        )
        if not ok or distance == 0:
            return

        doc = base_feature.Document
        try:
            make_push_pull(doc, base_feature, face, distance)
            doc.recompute()
        except ValueError as e:
            QtGui.QMessageBox.warning(FreeCADGui.getMainWindow(), "Push/Pull failed", str(e))


FreeCADGui.addCommand("PushPull_PushPullFace", PushPullFaceCommand())
