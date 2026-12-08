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

from freehand.curved import _domain_samples, distance_to_point_function
from freehand.feature import _base_and_target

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


# A picked edge or face gives one distance when all its sample points agree
# to within this (mm).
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
            "Up to: click a vertex, edge or face in the 3D view to move the face "
            "through it (flat faces: anything parallel; round faces: anything coaxial).")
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

    def _distance_function(self):
        """(f, kind): f maps a point in global coordinates to the distance
        that puts the target face through it; kind is the target surface
        type. None if the target face can no longer be found."""
        obj = self.obj
        base_shape, face = _base_and_target(obj)
        if face is None:
            return None
        kind = getattr(obj, "TargetSurface", "") or "Plane"
        if kind == "Plane":
            p0 = face.Vertexes[0].Point
            n = face.normalAt(0, 0)
            n.normalize()
            local = lambda q: (q - p0).dot(n)  # noqa: E731
        else:
            local = distance_to_point_function(base_shape, face)
        body = obj.getParentGeoFeatureGroup()
        to_local = body.getGlobalPlacement().inverse() if body is not None \
            else FreeCAD.Placement()
        return (lambda q: local(to_local.multVec(q))), kind

    def distance_to(self, shape):
        """Distance that makes the target face pass through shape (a Vertex,
        Edge or Face in global coordinates): every point of shape must be
        at the same distance, so a flat target takes a vertex or anything
        parallel, a round target a vertex or anything coaxial. Returns
        (distance, None), or (None, reason)."""
        found = self._distance_function()
        if found is None:
            return None, "The face being moved can no longer be found."
        f, kind = found
        if isinstance(shape, Part.Vertex):
            return f(shape.Point), None
        if isinstance(shape, Part.Edge):
            what = "edge"
            points = shape.discretize(16)
        elif isinstance(shape, Part.Face):
            what = "face"
            # Tessellation alone is not enough: a flat disc tessellates to
            # rim points only, which made a disc look coaxial. Add interior
            # points from the face's own parameter domain.
            size = max(shape.BoundBox.DiagonalLength / 40, 1e-3)
            points = list(shape.tessellate(size)[0]) + [v.Point for v in shape.Vertexes]
            points += [q for q, _ in _domain_samples(shape)]
        else:
            return None, "Pick a vertex, an edge or a face."
        values = [f(q) for q in points]
        if max(values) - min(values) > _FLAT_TOL:
            if kind == "Plane":
                return None, (f"That {what} is not parallel to the face being moved. "
                              "Pick a vertex, or a parallel edge or face.")
            return None, (f"That {what} is not coaxial with the round face being moved. "
                          "Pick a vertex, or a coaxial edge or face.")
        return values[0], None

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
        self.distance.blockSignals(True)
        self.distance.setProperty("rawValue", d)
        self.distance.blockSignals(False)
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
