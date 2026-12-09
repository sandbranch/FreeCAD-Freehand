"""GUI commands for the Freehand workbench."""

import os

import FreeCAD
import FreeCADGui
import Part

from freehand.curved import is_supported_curved
from freehand.feature import push_pull_clicked
from freehand.primitive import edit_for

# Distance the task panel opens with for a new Push/Pull, in mm.
DEFAULT_DISTANCE = 5.0

_ICON_DIR = os.path.join(os.path.dirname(os.path.dirname(__file__)), "Resources", "icons")


class PushPullFaceCommand:
    def GetResources(self):
        return {
            "Pixmap": os.path.join(_ICON_DIR, "PushPull.svg"),
            "MenuText": "Push/Pull Face",
            "ToolTip": "With nothing selected: drag a face to push or pull it, or "
                       "click it to type a distance. With a face selected: open "
                       "the Push/Pull panel for it",
        }

    def IsActive(self):
        # One task dialog at a time: not while a Push/Pull (or any other
        # task panel) is open.
        if FreeCADGui.Control.activeDialog():
            return False
        sel = FreeCADGui.Selection.getSelectionEx()
        if not sel:
            # Nothing selected: start the click-and-drag mode.
            return FreeCAD.ActiveDocument is not None and \
                FreeCADGui.ActiveDocument is not None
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
        sels = FreeCADGui.Selection.getSelectionEx()
        if not sels:
            from freehand.tool import PushPullTool
            PushPullTool(FreeCAD.ActiveDocument)
            return
        sel = sels[0]
        base_feature = sel.Object
        face = sel.SubObjects[0]
        doc = base_feature.Document

        # A plain Box or Cylinder: change its own dimension, no Body
        # (freehand/primitive.py). The face in global coordinates comes
        # from the unresolved selection, which carries every placement.
        raw = FreeCADGui.Selection.getSelectionEx("", 0)
        gface = raw[0].Object.getSubObject(raw[0].SubElementNames[0]) if raw else None
        edit = edit_for(base_feature, gface, raw[0].Object, raw[0].SubElementNames[0]) \
            if isinstance(gface, Part.Face) else None
        if edit is not None:
            from freehand.taskpanel import PushPullTaskPanel
            doc.openTransaction("Push/Pull")
            edit.Distance = DEFAULT_DISTANCE
            doc.recompute()
            FreeCADGui.Selection.clearSelection()
            FreeCADGui.Control.showDialog(PushPullTaskPanel(edit, is_new=True))
            return

        # One undo step for the whole create session, including wrapping a
        # loose solid into a new Body. The task panel commits it on OK and
        # aborts it on Cancel (freehand/taskpanel.py).
        doc.openTransaction("Push/Pull")
        try:
            obj = push_pull_clicked(doc, base_feature, face, DEFAULT_DISTANCE, gface,
                                    raw[0].Object if raw else None,
                                    raw[0].SubElementNames[0] if raw else None)
            doc.recompute()
        except ValueError as e:
            doc.abortTransaction()
            FreeCAD.Console.PrintError(f"Push/Pull: {e}\n")
            try:
                FreeCADGui.getMainWindow().statusBar().showMessage(f"Push/Pull: {e}", 8000)
            except Exception:
                pass
            return
        FreeCADGui.Selection.clearSelection()
        obj.ViewObject.Proxy.is_new = True
        FreeCADGui.ActiveDocument.setEdit(obj, 0)


class MoveCommand:
    def GetResources(self):
        return {
            "Pixmap": os.path.join(_ICON_DIR, "Move.svg"),
            "MenuText": "Move",
            "ToolTip": "Drag an object to move it, snapping to corners and edges "
                       "of other objects; click it to type an offset",
        }

    def IsActive(self):
        return FreeCAD.ActiveDocument is not None and \
            FreeCADGui.ActiveDocument is not None and \
            not FreeCADGui.Control.activeDialog()

    def Activated(self):
        from freehand.move import MoveTool
        FreeCADGui.Selection.clearSelection()
        MoveTool(FreeCAD.ActiveDocument)


FreeCADGui.addCommand("Freehand_PushPull", PushPullFaceCommand())
FreeCADGui.addCommand("Freehand_Move", MoveCommand())
