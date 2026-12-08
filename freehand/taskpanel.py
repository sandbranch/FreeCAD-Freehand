"""Task panel for creating and editing a Push/Pull feature.

The preview is the feature itself: every change to the distance sets
obj.Distance and recomputes, so what you see while typing or scrolling is
exactly what OK commits. CLAUDE.md Spike 2 measured that the planar
mechanic is cheap (a few ms) and fails cleanly (an empty shape or a
catchable exception, never a hang) on impossible distances, and Spike 6
measured 5 to 60 ms for curved faces, so a full recompute per change is
affordable. No separate preview shape is needed.

Undo: the whole create-or-edit session is one transaction. Creation opens
it in commands.py before the feature is added; an edit opens it here. OK
commits it, Cancel aborts it, which removes a new feature (and the Body
it may have wrapped a loose solid into) or restores the old distance.

Errors (zero distance, an over-deep pull, a refused curved offset) are
shown in the panel and OK is refused while the feature is invalid. No
modal message box: it would hang a test run with no one to click it.
"""

import FreeCAD
import FreeCADGui
from PySide import QtCore, QtGui

# The panel currently open, if any. Lets tests drive the real panel.
_active_panel = None


def active_panel():
    return _active_panel


class PushPullTaskPanel:
    def __init__(self, obj, is_new):
        global _active_panel
        self.obj = obj
        self.doc = obj.Document
        self.is_new = is_new
        if not is_new:
            self.doc.openTransaction("Edit Push/Pull")

        self.form = QtGui.QWidget()
        self.form.setWindowTitle("Push/Pull")
        layout = QtGui.QFormLayout(self.form)

        self.distance = FreeCADGui.UiLoader().createWidget("Gui::QuantitySpinBox")
        self.distance.setProperty("unit", "mm")
        self.distance.setProperty("minimum", -1e7)
        self.distance.setProperty("maximum", 1e7)
        self.distance.setProperty("singleStep", 1.0)
        self.distance.setProperty("rawValue", obj.Distance.Value)
        self.distance.setToolTip(
            "Positive pushes the face outward (adds material), "
            "negative pulls it inward (removes material)")
        layout.addRow("Distance:", self.distance)

        hint = QtGui.QLabel("Positive pushes (adds material), negative pulls (removes material).")
        hint.setWordWrap(True)
        layout.addRow(hint)

        self.status = QtGui.QLabel()
        self.status.setWordWrap(True)
        self.status.setStyleSheet("color: #c0392b;")
        layout.addRow(self.status)

        self.distance.valueChanged.connect(self._on_value_changed)
        self._update_status()
        _active_panel = self

    # Live preview -------------------------------------------------------

    def _on_value_changed(self, *args):
        self.set_distance(self.distance.property("rawValue"))

    def set_distance(self, value):
        """Apply a distance to the feature and recompute it (the preview)."""
        self.obj.Distance = value
        self.doc.recompute()
        self._update_status()

    def error_text(self):
        """Why the feature is currently invalid, or '' if it is fine."""
        if self.obj.Distance.Value == 0:
            return "Enter a non-zero distance."
        if "Invalid" in self.obj.State or not self.obj.Shape.Faces:
            text = ""
            try:
                text = self.obj.getStatusString()
            except Exception:
                pass
            if not text or text == "Valid":
                text = "This distance does not give a valid solid."
            return text
        return ""

    def _update_status(self):
        self.status.setText(self.error_text())

    # Task dialog protocol -----------------------------------------------

    def getStandardButtons(self):
        return QtGui.QDialogButtonBox.Ok | QtGui.QDialogButtonBox.Cancel

    def accept(self):
        global _active_panel
        # The spin box can hold an unapplied value if the last edit did not
        # emit valueChanged yet; apply whatever it shows.
        value = self.distance.property("rawValue")
        if value != self.obj.Distance.Value:
            self.set_distance(value)
        self._update_status()
        if self.error_text():
            return False
        self.doc.commitTransaction()
        _active_panel = None
        FreeCADGui.ActiveDocument.resetEdit()
        return True

    def reject(self):
        global _active_panel
        _active_panel = None
        # Abort before leaving edit mode: resetEdit() closes (commits) the
        # active transaction. Aborting a create deletes the feature in edit,
        # which ends edit mode by itself; only an edit still needs resetEdit.
        self.doc.abortTransaction()
        if FreeCADGui.ActiveDocument.getInEdit() is not None:
            FreeCADGui.ActiveDocument.resetEdit()
        self.doc.recompute()
        return True
