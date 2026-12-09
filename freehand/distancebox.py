"""Pieces shared by everything that edits a Push/Pull distance: the task
panel, the click popup and the drag tool.

- DistanceBox: a Gui::QuantitySpinBox (units and arithmetic like the rest of
  FreeCAD) whose stepping snaps to the grid when Snap to grid is on, and
  that can show an exact value without rounding it.
- Grid preferences: SnapToGrid and GridStep in Freehand's own preference
  group; the step starts from Draft's grid spacing.
- feature_error(): why a Push/Pull feature is currently invalid, or ''.

Snap to grid: stepping the distance (scroll wheel, arrow keys, Page
Up/Down, the spin box arrows) lands on multiples of the grid step, so 7.3
steps up to 10 on a 5 mm grid. Typed values and Up to picks stay exact: a
typed number or a flush pick means exactly that.
"""

import math

import FreeCAD
import FreeCADGui
from PySide import QtCore

PREFS = "User parameter:BaseApp/Preferences/Mod/Freehand"
_DRAFT_PREFS = "User parameter:BaseApp/Preferences/Mod/Draft"


def prefs():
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


def snap_enabled():
    return prefs().GetBool("SnapToGrid", False)


def save_grid(enabled, step):
    prefs().SetBool("SnapToGrid", bool(enabled))
    prefs().SetString("GridStep", f"{step:g} mm")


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


def snap_value(value, grid):
    """value rounded to the nearest grid line (for dragging)."""
    return round(round(value / grid) * grid, 9)


def feature_error(obj):
    """Why a Push/Pull feature is currently invalid, or '' if it is fine.
    A distance of 0 is valid (the shape passes through); the task panel
    refuses it on its own, as a Push/Pull that does nothing. A primitive
    edit (freehand/primitive.py) says itself."""
    if hasattr(obj, "edit_error"):
        return obj.edit_error()
    if "Invalid" in obj.State or not obj.Shape.Faces:
        text = ""
        try:
            text = obj.getStatusString()
        except Exception:
            pass
        if not text or text == "Valid":
            text = "This distance does not give a valid solid."
        return text
    return ""


class DistanceBox:
    """A distance spin box. on_change(value) gets every valid value: typed
    values as typed, stepped values snapped to the grid when snapping is
    on (current() gives the value stepping counts from). show() displays
    a value without emitting it, for exact values the box would round."""

    def __init__(self, value, on_change, current):
        self.on_change = on_change
        self.current = current
        self.widget = FreeCADGui.UiLoader().createWidget("Gui::QuantitySpinBox")
        w = self.widget
        w.setProperty("unit", "mm")
        w.setProperty("minimum", -1e7)
        w.setProperty("maximum", 1e7)
        w.setProperty("rawValue", value)
        w.setToolTip("Positive pushes the face outward (adds material), "
                     "negative pulls it inward (removes material)")
        self.stepping = False
        self._filter = _StepFilter(self)
        w.installEventFilter(self._filter)
        w.valueChanged.connect(self._on_value_changed)
        self.refresh_step()

    def refresh_step(self):
        """One step of the box is one grid line when snapping."""
        step = default_grid_step() if snap_enabled() else 1.0
        self.widget.setProperty("singleStep", step)

    def show(self, value):
        self.widget.blockSignals(True)
        self.widget.setProperty("rawValue", value)
        self.widget.blockSignals(False)

    def value(self):
        return self.widget.property("rawValue")

    def _on_value_changed(self, *args):
        value = self.value()
        if self.stepping and snap_enabled():
            snapped = snap_step(self.current(), value, default_grid_step())
            if snapped != value:
                self.show(snapped)
                value = snapped
        self.on_change(value)


class _StepFilter(QtCore.QObject):
    """Marks distance changes that come from stepping (wheel, arrow keys,
    Page Up/Down, the spin box's own arrow buttons) rather than typing, so
    only those snap to the grid. Wheel and key events are delivered here
    and re-sent straight to the widget with the flag set (calling event()
    directly does not pass through filters again); a mouse press on the
    spin box itself (typing clicks go to its line edit child) holds the
    flag until release, which covers the auto-repeat of a held arrow."""

    _STEP_KEYS = (QtCore.Qt.Key_Up, QtCore.Qt.Key_Down,
                  QtCore.Qt.Key_PageUp, QtCore.Qt.Key_PageDown)

    def __init__(self, box):
        super().__init__()
        self.box = box

    def eventFilter(self, watched, event):
        t = event.type()
        if t == QtCore.QEvent.Wheel or (
                t == QtCore.QEvent.KeyPress and event.key() in self._STEP_KEYS):
            self.box.stepping = True
            try:
                watched.event(event)
            finally:
                self.box.stepping = False
            return True
        if t == QtCore.QEvent.MouseButtonPress:
            self.box.stepping = True
        elif t == QtCore.QEvent.MouseButtonRelease:
            self.box.stepping = False
        return False
