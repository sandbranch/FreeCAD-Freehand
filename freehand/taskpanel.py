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

Up to: while the panel is open, clicking a vertex, an edge or a face
anywhere in the document sets the distance that makes the target face pass
through it (SketchUp's inference idea without a drag UI). Flat targets take
a vertex or anything parallel; round targets (cylinder, cone, sphere,
torus) take a vertex or anything coaxial, which sets the new radius. The
pick comes from getSelectionEx(resolve=0), whose SubObjects carry every
parent placement (global coordinates); its points are moved into the
Body's frame, where the target face and its distance function live.

Snap to grid, the distance box and the error text are shared with the
drag tool and its popup: see freehand/distancebox.py.
"""

import FreeCAD
import FreeCADGui
from PySide import QtCore, QtGui

from freehand import distancebox, upto
from freehand.distancebox import DistanceBox, feature_error

# Re-exported for callers and tests that used them from here.
PREFS = distancebox.PREFS
default_grid_step = distancebox.default_grid_step
snap_step = distancebox.snap_step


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

        self.box = DistanceBox(obj.Distance.Value, self.set_distance,
                               lambda: self.obj.Distance.Value)
        self.distance = self.box.widget
        layout.addRow("Distance:", self.distance)

        hint = QtGui.QLabel("Positive pushes (adds material), negative pulls (removes material).")
        hint.setWordWrap(True)
        layout.addRow(hint)

        self.status = QtGui.QLabel()
        self.status.setWordWrap(True)
        self.status.setStyleSheet("color: #c0392b;")
        layout.addRow(self.status)

        grid_row = QtGui.QWidget()
        grid_layout = QtGui.QHBoxLayout(grid_row)
        grid_layout.setContentsMargins(0, 0, 0, 0)
        self.snap = QtGui.QCheckBox("Snap to grid")
        self.snap.setToolTip(
            "Scrolling or stepping the distance lands on multiples of the grid "
            "step. Typed values and Up to picks stay exact.")
        self.snap.setChecked(distancebox.snap_enabled())
        self.grid = FreeCADGui.UiLoader().createWidget("Gui::QuantitySpinBox")
        self.grid.setProperty("unit", "mm")
        self.grid.setProperty("minimum", 0.001)
        self.grid.setProperty("maximum", 1e6)
        self.grid.setProperty("rawValue", default_grid_step())
        self.grid.setToolTip("Grid step")
        grid_layout.addWidget(self.snap)
        grid_layout.addWidget(self.grid)
        layout.addRow(grid_row)
        self.snap.toggled.connect(self._on_snap_changed)
        self.grid.valueChanged.connect(self._on_snap_changed)

        up_to = QtGui.QLabel(
            "Up to: click a vertex, edge or face in the 3D view to move the face "
            "through it (flat faces: anything parallel; round faces: anything coaxial).")
        up_to.setWordWrap(True)
        layout.addRow(up_to)
        self.pick_info = QtGui.QLabel()
        self.pick_info.setWordWrap(True)
        layout.addRow(self.pick_info)

        self._update_status()
        FreeCADGui.Selection.clearSelection()
        self._observer = _PickObserver(self)
        FreeCADGui.Selection.addObserver(self._observer)
        _active_panel = self

    # Live preview -------------------------------------------------------

    # Snap to grid -------------------------------------------------------

    def grid_step(self):
        return self.grid.property("rawValue")

    def _on_snap_changed(self, *args):
        distancebox.save_grid(self.snap.isChecked(), self.grid_step())
        self.box.refresh_step()

    def set_distance(self, value):
        """Apply a distance to the feature and recompute it (the preview)."""
        self.obj.Distance = value
        self.doc.recompute()
        self._update_status()

    def error_text(self):
        """Why the feature is currently invalid, or '' if it is fine. A
        distance of 0 is valid for the feature (it passes the shape
        through) but pointless as a new or kept Push/Pull, so the panel
        refuses it."""
        if abs(self.obj.Distance.Value) < 1e-9:
            return "A distance of 0 changes nothing: enter a distance to push or pull."
        return feature_error(self.obj)

    def _update_status(self):
        self.status.setText(self.error_text())

    # Up to: pick a vertex, edge or face ---------------------------------

    def distance_to(self, shape):
        """Up to distance for a picked shape: see freehand/upto.py.
        Returns (distance, None), or (None, reason)."""
        return upto.distance_to(upto.distance_function(self.obj), shape)

    def pick(self, shape, label=""):
        """Apply an Up to pick: set the distance and say what happened."""
        d, reason = self.distance_to(shape)
        if d is None:
            self.pick_info.setText(reason)
            return False
        if abs(d) < 1e-9:
            self.pick_info.setText(f"{label} is level with the face already.".strip())
            return False
        self.pick_info.setText(f"Flush with {label}.".strip() if label else "")
        # Apply the exact value to the feature and only show it in the box:
        # Gui::QuantitySpinBox rounds its value to the displayed decimals
        # (measured: 2.236 became 2.24), which would make a flush pick on a
        # non-round dimension miss by up to half a display step.
        self.box.show(d)
        self.set_distance(d)
        return True

    def _on_selection(self):
        """Deferred from the selection observer: read the newest pick with
        resolve=0 (top-level object, full sub-path, global coordinates)."""
        if _active_panel is not self:
            return
        sel = FreeCADGui.Selection.getSelectionEx("", 0)
        FreeCADGui.Selection.clearSelection()
        if not sel or not sel[-1].SubElementNames:
            return
        item = sel[-1]
        sub = item.SubElementNames[-1]
        shape = item.Object.getSubObject(sub)
        label = item.Object.Label + "." + sub if sub else item.Object.Label
        # The sub-path names the leaf object too; show that, not the Body.
        parts = sub.split(".")
        if len(parts) > 1:
            leaf = item.Object.getSubObject(".".join(parts[:-1]) + ".", retType=1)
            if leaf is not None:
                label = f"{leaf.Label}.{parts[-1]}"
        self.pick(shape, label)

    def _close(self):
        global _active_panel
        _active_panel = None
        FreeCADGui.Selection.removeObserver(self._observer)

    # Task dialog protocol -----------------------------------------------

    def getStandardButtons(self):
        return QtGui.QDialogButtonBox.Ok | QtGui.QDialogButtonBox.Cancel

    def accept(self):
        # Every valid edit of the box has already been applied through
        # valueChanged. Don't re-apply the box's value here: it is rounded
        # to the displayed decimals, while an Up to pick applies the exact
        # distance.
        self._update_status()
        if self.error_text():
            return False
        self.doc.commitTransaction()
        self._close()
        if FreeCADGui.ActiveDocument.getInEdit() is not None:
            FreeCADGui.ActiveDocument.resetEdit()
        return True

    def reject(self):
        self._close()
        # Abort before leaving edit mode: resetEdit() closes (commits) the
        # active transaction. Aborting a create deletes the feature in edit,
        # which ends edit mode by itself; only an edit still needs resetEdit.
        self.doc.abortTransaction()
        if FreeCADGui.ActiveDocument.getInEdit() is not None:
            FreeCADGui.ActiveDocument.resetEdit()
        self.doc.recompute()
        return True


class _PickObserver:
    """Selection observer for Up to. The work is deferred to the event loop:
    recomputing and clearing the selection from inside FreeCAD's selection
    callback would change the selection while it is being reported."""

    def __init__(self, panel):
        self.panel = panel

    def addSelection(self, doc, obj, sub, pnt):
        if sub:
            QtCore.QTimer.singleShot(0, self.panel._on_selection)
