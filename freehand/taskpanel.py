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

Up to: while the panel is open, clicking a vertex, an edge or a parallel
flat face anywhere in the document sets the distance that makes the
target face flush with it (SketchUp's inference idea without a drag UI).
Flat target faces only for now. Everything is compared in global
coordinates: the pick comes from getSelectionEx(resolve=0), whose
SubObjects carry every parent placement, and the target face is taken
from the BaseFeature shape (Body-local) and moved by the Body's global
placement.

Snap to grid: when on, stepping the distance (scroll wheel, arrow keys,
Page Up/Down, the spin box arrows) lands on multiples of the grid step,
so 7.3 steps up to 10 on a 5 mm grid. Typed values and Up to picks stay
exact: a typed number or a flush pick means exactly that. The setting and
the step are kept in Freehand's preferences; the step starts from Draft's
grid spacing.
"""


import math

import FreeCAD
import FreeCADGui
import Part
from PySide import QtCore, QtGui

from freehand.feature import target_face

PREFS = "User parameter:BaseApp/Preferences/Mod/Freehand"
_DRAFT_PREFS = "User parameter:BaseApp/Preferences/Mod/Draft"


def _prefs():
    return FreeCAD.ParamGet(PREFS)


def default_grid_step():
    """Grid step in mm: Freehand's saved step, else Draft's grid spacing,
    else 1 mm."""
    for group, key in ((PREFS, "GridStep"), (_DRAFT_PREFS, "gridSpacing")):
        text = FreeCAD.ParamGet(group).GetString(key, "")
        if text:
            try:
                value = FreeCAD.Units.Quantity(text).Value
            except Exception:
                continue
            if value > 0:
                return value
    return 1.0


def snap_step(old, new, grid):
    """Where a step from old towards new lands on a grid of size grid: the
    step count is kept (one arrow press is one grid line, Page Up is ten)
    but counted from the grid line on the near side of old, so an off-grid
    value moves onto the grid instead of staying off it."""
    steps = round((new - old) / grid)
    if steps == 0:
        return old
    eps = 1e-9
    if steps > 0:
        base = math.floor(old / grid + eps) * grid
    else:
        base = math.ceil(old / grid - eps) * grid
    return round(base + steps * grid, 9)


# A face counts as parallel when its normal is within this of the target's.
_PARALLEL_TOL = 1e-6
# An edge counts as parallel to the target plane when all its points lie
# within this distance (mm) of one plane parallel to it.
_FLAT_TOL = 1e-6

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

        grid_row = QtGui.QWidget()
        grid_layout = QtGui.QHBoxLayout(grid_row)
        grid_layout.setContentsMargins(0, 0, 0, 0)
        self.snap = QtGui.QCheckBox("Snap to grid")
        self.snap.setToolTip(
            "Scrolling or stepping the distance lands on multiples of the grid "
            "step. Typed values and Up to picks stay exact.")
        self.snap.setChecked(_prefs().GetBool("SnapToGrid", False))
        self.grid = FreeCADGui.UiLoader().createWidget("Gui::QuantitySpinBox")
        self.grid.setProperty("unit", "mm")
        self.grid.setProperty("minimum", 0.001)
        self.grid.setProperty("maximum", 1e6)
        self.grid.setProperty("rawValue", default_grid_step())
        self.grid.setToolTip("Grid step")
        grid_layout.addWidget(self.snap)
        grid_layout.addWidget(self.grid)
        layout.addRow(grid_row)
        self._stepping = False
        self._step_filter = _StepFilter(self)
        self.distance.installEventFilter(self._step_filter)
        self.snap.toggled.connect(self._on_snap_changed)
        self.grid.valueChanged.connect(self._on_snap_changed)
        self._apply_step()

        up_to = QtGui.QLabel(
            "Up to: click a vertex, an edge or a parallel face in the 3D view "
            "to make the face flush with it.")
        up_to.setWordWrap(True)
        layout.addRow(up_to)
        self.pick_info = QtGui.QLabel()
        self.pick_info.setWordWrap(True)
        layout.addRow(self.pick_info)

        self.distance.valueChanged.connect(self._on_value_changed)
        self._update_status()
        FreeCADGui.Selection.clearSelection()
        self._observer = _PickObserver(self)
        FreeCADGui.Selection.addObserver(self._observer)
        _active_panel = self

    # Live preview -------------------------------------------------------

    def _on_value_changed(self, *args):
        value = self.distance.property("rawValue")
        if self._stepping and self.snap.isChecked():
            snapped = snap_step(self.obj.Distance.Value, value, self.grid_step())
            if snapped != value:
                self.distance.blockSignals(True)
                self.distance.setProperty("rawValue", snapped)
                self.distance.blockSignals(False)
                value = snapped
        self.set_distance(value)

    # Snap to grid -------------------------------------------------------

    def grid_step(self):
        return self.grid.property("rawValue")

    def _apply_step(self):
        """One step of the distance box is one grid line when snapping."""
        step = self.grid_step() if self.snap.isChecked() else 1.0
        self.distance.setProperty("singleStep", step)

    def _on_snap_changed(self, *args):
        _prefs().SetBool("SnapToGrid", self.snap.isChecked())
        _prefs().SetString("GridStep", f"{self.grid_step():g} mm")
        self._apply_step()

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

    # Up to: pick a vertex, edge or face ---------------------------------

    def _target_plane(self):
        """(point, unit normal) of the target face's original plane, in
        global coordinates, or None for a curved target."""
        obj = self.obj
        if (getattr(obj, "TargetSurface", "") or "Plane") != "Plane":
            return None
        face = target_face(obj)
        if face is None:
            return None
        point = face.Vertexes[0].Point
        normal = face.normalAt(0, 0)
        body = obj.getParentGeoFeatureGroup()
        if body is not None:
            pl = body.getGlobalPlacement()
            point = pl.multVec(point)
            normal = pl.Rotation.multVec(normal)
        normal.normalize()
        return point, normal

    def distance_to(self, shape):
        """Distance that makes the target face flush with shape (a Vertex,
        Edge or Face in global coordinates). Returns (distance, None), or
        (None, reason) when shape gives no single flush distance."""
        plane = self._target_plane()
        if plane is None:
            return None, "Up to works on flat faces for now."
        p, n = plane
        if isinstance(shape, Part.Vertex):
            return (shape.Point - p).dot(n), None
        if isinstance(shape, Part.Edge):
            heights = [(v - p).dot(n) for v in shape.discretize(16)]
            if max(heights) - min(heights) > _FLAT_TOL:
                return None, ("That edge is not parallel to the face being moved. Pick a "
                              "vertex, a parallel edge or a parallel face.")
            return heights[0], None
        if isinstance(shape, Part.Face):
            if not isinstance(shape.Surface, Part.Plane) or \
                    abs(abs(shape.normalAt(0, 0).dot(n)) - 1) > _PARALLEL_TOL:
                return None, ("That face is not parallel to the face being moved. Pick a "
                              "vertex, a parallel edge or a parallel face.")
            return (shape.Vertexes[0].Point - p).dot(n), None
        return None, "Pick a vertex, an edge or a face."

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
        self.distance.setProperty("rawValue", round(d, 9))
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
        # The spin box can hold an unapplied value if the last edit did not
        # emit valueChanged yet; apply whatever it shows.
        value = self.distance.property("rawValue")
        if value != self.obj.Distance.Value:
            self.set_distance(value)
        self._update_status()
        if self.error_text():
            return False
        self.doc.commitTransaction()
        self._close()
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


class _StepFilter(QtCore.QObject):
    """Marks distance changes that come from stepping (wheel, arrow keys,
    Page Up/Down, the spin box's own arrow buttons) rather than typing, so
    only those snap to the grid. Wheel and key events are delivered here
    and re-sent straight to the widget with the flag set; a mouse press on
    the spin box itself (typing clicks go to its line edit child) holds the
    flag until release, which covers the auto-repeat of a held arrow."""

    _STEP_KEYS = (QtCore.Qt.Key_Up, QtCore.Qt.Key_Down,
                  QtCore.Qt.Key_PageUp, QtCore.Qt.Key_PageDown)

    def __init__(self, panel):
        super().__init__()
        self.panel = panel

    def eventFilter(self, watched, event):
        t = event.type()
        if t == QtCore.QEvent.Wheel or (
                t == QtCore.QEvent.KeyPress and event.key() in self._STEP_KEYS):
            self.panel._stepping = True
            try:
                watched.event(event)
            finally:
                self.panel._stepping = False
            return True
        if t == QtCore.QEvent.MouseButtonPress:
            self.panel._stepping = True
        elif t == QtCore.QEvent.MouseButtonRelease:
            self.panel._stepping = False
        return False
