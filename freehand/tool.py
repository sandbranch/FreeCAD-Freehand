"""Push/Pull mode: click or drag faces directly in the 3D view.

Started by the Push/Pull command when no face is selected. While it is on:

- Press on a face and drag: the face follows the mouse along its normal
  (live preview: the feature itself is recomputed, as in the task panel)
  and is applied on release, as one undo step. No popup.
- Click a face without dragging: a small distance box opens next to the
  cursor. Typing or stepping previews live; Enter applies, Esc cancels.
  Clicking another face applies it (if valid) and starts the next one.
- Esc while dragging cancels that drag; Esc otherwise, or Close in the
  task view, ends the mode.

Snap to grid (freehand/distancebox.py) also applies to dragging: the
dragged distance is rounded to the nearest grid line.

The drag maps the mouse onto the face normal in screen space: the picked
point P and P + n are projected to the viewport, and the mouse movement is
measured along that screen direction. When the normal points almost
straight at the camera that direction is too short to use, and moving the
mouse up pushes instead.

Mouse events are taken with a Qt event filter on the 3D view's OpenGL
widget, before Quarter, Coin and the navigation style see them. Coin event
callbacks (addEventCallbackPivy) were tried first and measured not to
work: the navigation style processes events before the scene graph, so in
Blender style the left-button release never arrived (the drag was never
committed and FreeCAD selected the face instead), and in Gesture style not
even the press did. With the filter, a left press on a supported face and
the moves and release that follow are ours; everything else passes
through untouched, so navigation works as usual in every style.
"""

import FreeCAD
import FreeCADGui
import Part
from PySide import QtCore, QtGui

from freehand import distancebox
from freehand.curved import is_supported_curved
from freehand.distancebox import DistanceBox, feature_error
from freehand.feature import make_push_pull

# Distance a click (no drag) starts the popup with, in mm.
DEFAULT_DISTANCE = 5.0
# Mouse movement, in pixels, before a press becomes a drag.
DRAG_THRESHOLD = 4
# Below this many pixels per mm along the normal, drag by moving up instead.
MIN_PIXELS_PER_MM = 0.05

_active_tool = None


def active_tool():
    return _active_tool


def _supported(face):
    return isinstance(face, Part.Face) and (
        isinstance(face.Surface, Part.Plane) or is_supported_curved(face))


class _Target:
    """A face under the mouse: what make_push_pull needs, plus the picked
    point and the outward normal there, in global coordinates."""

    def __init__(self, base, face, point, normal):
        self.base = base        # object to push-pull (the leaf feature)
        self.face = face        # face as the Push/Pull command reads it
        self.point = point      # global
        self.normal = normal    # global, unit, pointing out of the material


def target_at(view, pos):
    """The supported face under viewport position pos, or None."""
    info = view.getObjectInfo((int(pos[0]), int(pos[1])))
    if not info or not str(info.get("Component", "")).startswith("Face"):
        return None
    doc = FreeCAD.getDocument(info["Document"])
    top = info.get("ParentObject") or doc.getObject(info["Object"])
    sub = info.get("SubName") or info["Component"]
    # Resolve through the selection, exactly as the command does, so the
    # face arrives in the frame make_push_pull expects (Body-local for a
    # feature in a Body, placed for a loose solid; CLAUDE.md Spike 6).
    FreeCADGui.Selection.clearSelection()
    FreeCADGui.Selection.addSelection(doc.Name, top.Name, sub)
    sel = FreeCADGui.Selection.getSelectionEx()
    FreeCADGui.Selection.clearSelection()
    if not sel or not sel[0].SubObjects:
        return None
    base, face = sel[0].Object, sel[0].SubObjects[0]
    if not _supported(face):
        return None
    # Normal at the picked point, in global coordinates, pointing out of
    # the material (tested against the solid, not assumed from flags).
    gface = top.getSubObject(sub)
    # Coin picks on the tessellated mesh, which lies slightly inside a
    # curved surface (measured on a cylinder: far enough that both sides of
    # the inside test below were inside, flipping the normal). Project the
    # pick onto the exact surface first.
    picked = FreeCAD.Vector(info["x"], info["y"], info["z"])
    u, v = gface.Surface.parameter(picked)
    point = gface.Surface.value(u, v)
    normal = gface.normalAt(u, v)
    prefix = sub.rsplit(".", 1)[0] + "." if "." in sub else ""
    solid = top.getSubObject(prefix) if prefix else top.Shape
    eps = max(1e-3, solid.BoundBox.DiagonalLength * 1e-5)
    if solid.isInside(point + normal * eps, 0.0, False):
        normal = -normal
    return _Target(base, face, point, normal)


class PushPullTool:
    def __init__(self, doc):
        global _active_tool
        self.doc = doc
        self.view = FreeCADGui.getDocument(doc.Name).ActiveView
        self.press = None       # (pos, target) of a press on a face
        self.drag = None        # (obj, target, screen axis, origin) while dragging
        self.popup = None
        self._pending = None    # latest drag distance not yet applied
        self.last_global_pos = None
        self.widget = self.view.graphicsView().viewport()
        self._filter = _ViewFilter(self)
        self.widget.installEventFilter(self._filter)
        self.view.graphicsView().installEventFilter(self._filter)
        self.panel = ToolPanel(self)
        FreeCADGui.Control.showDialog(self.panel)
        _active_tool = self

    # Ending the mode ---------------------------------------------------

    def _close_popup(self):
        """Apply the open popup if its value is valid, else cancel it."""
        if self.popup is not None and not self.popup.finish(apply=True):
            self.popup.finish(apply=False)

    def stop(self):
        """End the mode: finish a popup edit, drop a drag, unhook events.
        Safe to call twice (Esc and the task view's Close both end here)."""
        global _active_tool
        self._close_popup()
        if self.drag is not None:
            self._end_drag(apply=False)
        if self._filter is not None:
            self.widget.removeEventFilter(self._filter)
            self.view.graphicsView().removeEventFilter(self._filter)
            self._filter = None
        _active_tool = None

    def tracking(self):
        return self.press is not None or self.drag is not None

    def to_viewport(self, qpos):
        """Qt widget position -> Coin viewport position (device pixels,
        origin bottom left), the frame getObjectInfo and
        getPointOnViewport use."""
        dpr = self.widget.devicePixelRatioF()
        return (qpos.x() * dpr, (self.widget.height() - qpos.y()) * dpr)

    # The interaction, in viewport coordinates (testable without Coin) ----

    def mouse_down(self, pos):
        """Press: remember it if it is on a supported face. Returns True if
        the event is ours (so FreeCAD must not also select or navigate)."""
        self._close_popup()
        target = target_at(self.view, pos)
        if target is None:
            self.message("Push/Pull: press on a flat, cylindrical, conical, "
                         "spherical or toroidal face.")
            return False
        self.press = (pos, target)
        return True

    def mouse_move(self, pos):
        if self.drag is not None:
            self._pending = self._drag_distance(pos)
            QtCore.QTimer.singleShot(0, self._apply_pending)
            return True
        if self.press is None:
            return False
        p0, target = self.press
        if abs(pos[0] - p0[0]) + abs(pos[1] - p0[1]) < DRAG_THRESHOLD:
            return True
        self._start_drag(target, p0)
        self._pending = self._drag_distance(pos)
        self._apply_pending()
        return True

    def mouse_up(self, pos):
        if self.drag is not None:
            self._pending = self._drag_distance(pos)
            self._apply_pending()
            self._end_drag(apply=True)
            self.press = None
            return True
        if self.press is None:
            return False
        _, target = self.press
        self.press = None
        self._open_popup(target)
        return True

    def escape(self):
        if self.drag is not None:
            self._end_drag(apply=False)
            self.press = None
            self.message("Push/Pull: drag cancelled.")
        elif self.popup is not None:
            self.popup.finish(apply=False)
        else:
            self.stop()
            FreeCADGui.Control.closeDialog()

    # Dragging ----------------------------------------------------------

    def _create(self, target, distance):
        self.doc.openTransaction("Push/Pull")
        try:
            obj = make_push_pull(self.doc, target.base, target.face, distance)
            self.doc.recompute()
        except ValueError as e:
            self.doc.abortTransaction()
            self.message(f"Push/Pull: {e}")
            return None
        return obj

    def _start_drag(self, target, press_pos):
        obj = self._create(target, DEFAULT_DISTANCE)
        if obj is None:
            self.press = None
            return
        v = self.view
        p = target.point
        n = target.normal
        axis = self._screen_axis(p, n)
        self.ppm = (axis[0] ** 2 + axis[1] ** 2) ** 0.5
        self.drag = (obj, target, axis, press_pos)

    def _screen_axis(self, p, n):
        """Pixels per mm along n at p, as a screen vector. Viewport points
        are whole pixels, so measure over a long run (about 300 px): over
        1 mm (4 px at a typical zoom) rounding put 12% into the scale."""
        v = self.view
        s0 = v.getPointOnViewport(p)
        length = 10.0
        for _ in range(2):
            s1 = v.getPointOnViewport(p + n * length)
            dx, dy = s1[0] - s0[0], s1[1] - s0[1]
            px = (dx * dx + dy * dy) ** 0.5
            if px < 1:
                break
            if 150 <= px <= 600:
                break
            length = min(max(length * 300.0 / px, 1e-3), 1e6)
        return (dx / length, dy / length)

    def _drag_distance(self, pos):
        if self.drag is None:
            return None
        _, _, axis, origin = self.drag
        dx, dy = pos[0] - origin[0], pos[1] - origin[1]
        len2 = axis[0] ** 2 + axis[1] ** 2
        if len2 < MIN_PIXELS_PER_MM ** 2:
            # The normal points at the camera: moving up pushes. Use the
            # scale of a sideways millimetre at the picked point.
            d = dy / self._pixels_per_mm()
        else:
            d = (dx * axis[0] + dy * axis[1]) / len2
        if distancebox.snap_enabled():
            d = distancebox.snap_value(d, distancebox.default_grid_step())
        return d

    def _pixels_per_mm(self):
        _, target, _, _ = self.drag
        v = self.view
        side = v.getViewDirection().cross(target.normal)
        if side.Length < 1e-9:
            side = FreeCAD.Vector(1, 0, 0).cross(target.normal)
        side.normalize()
        a = v.getPointOnViewport(target.point)
        b = v.getPointOnViewport(target.point + side)
        return max(((a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2) ** 0.5, 1e-6)

    def _apply_pending(self):
        if self.drag is None or self._pending is None:
            return
        obj = self.drag[0]
        d, self._pending = self._pending, None
        if obj.Distance.Value != d:
            obj.Distance = d
            self.doc.recompute()
        self.message(f"Push/Pull: {d:.2f} mm" + (
            f"  ({feature_error(obj)})" if feature_error(obj) else ""))

    def _end_drag(self, apply):
        obj = self.drag[0]
        self.drag = None
        error = feature_error(obj) if apply else "cancelled"
        if apply and not error:
            self.doc.commitTransaction()
            self.message(f"Push/Pull: {obj.Distance.Value:.2f} mm applied.")
        else:
            self.doc.abortTransaction()
            self.doc.recompute()
            if apply:
                self.message(f"Push/Pull not applied: {error}")

    # Click popup -------------------------------------------------------

    def _open_popup(self, target):
        obj = self._create(target, DEFAULT_DISTANCE)
        if obj is None:
            return
        self.popup = DistancePopup(self, obj)
        self.popup.show_at(self.last_global_pos or QtGui.QCursor.pos())

    def popup_closed(self):
        self.popup = None

    # Feedback ----------------------------------------------------------

    def message(self, text):
        self.panel.set_message(text)
        try:
            FreeCADGui.getMainWindow().statusBar().showMessage(text, 4000)
        except Exception:
            pass


def _event_pos(event):
    """Mouse position as QPointF (Qt 6 position(), Qt 5 pos())."""
    return event.position() if hasattr(event, "position") else QtCore.QPointF(event.pos())


class _ViewFilter(QtCore.QObject):
    """Qt event filter on the 3D view (see the module docstring)."""

    def __init__(self, tool):
        super().__init__()
        self.tool = tool

    def eventFilter(self, watched, event):
        t = event.type()
        tool = self.tool
        if t == QtCore.QEvent.KeyPress and event.key() == QtCore.Qt.Key_Escape:
            tool.escape()
            return True
        if watched is not tool.widget:
            return False
        if t == QtCore.QEvent.MouseButtonPress and event.button() == QtCore.Qt.LeftButton:
            tool.last_global_pos = tool.widget.mapToGlobal(_event_pos(event).toPoint())
            return bool(tool.mouse_down(tool.to_viewport(_event_pos(event))))
        if t == QtCore.QEvent.MouseMove and tool.tracking():
            return bool(tool.mouse_move(tool.to_viewport(_event_pos(event))))
        if t == QtCore.QEvent.MouseButtonRelease and event.button() == QtCore.Qt.LeftButton \
                and tool.tracking():
            return bool(tool.mouse_up(tool.to_viewport(_event_pos(event))))
        if t == QtCore.QEvent.MouseButtonDblClick and event.button() == QtCore.Qt.LeftButton:
            # The first click of a double click already opened a popup;
            # don't let FreeCAD also start editing the object.
            return tool.popup is not None or tool.tracking()
        return False


class DistancePopup(QtGui.QFrame):
    """The small distance box next to a clicked face."""

    def __init__(self, tool, obj):
        super().__init__(FreeCADGui.getMainWindow(),
                         QtCore.Qt.Tool | QtCore.Qt.FramelessWindowHint)
        self.tool = tool
        self.obj = obj
        self.doc = obj.Document
        self.setFrameShape(QtGui.QFrame.StyledPanel)
        layout = QtGui.QVBoxLayout(self)
        layout.setContentsMargins(6, 6, 6, 6)
        title = QtGui.QLabel("<b>Push/Pull</b>  Enter applies, Esc cancels")
        layout.addWidget(title)
        self.box = DistanceBox(obj.Distance.Value, self.set_distance,
                               lambda: self.obj.Distance.Value)
        self.distance = self.box.widget
        layout.addWidget(self.distance)
        self.error = QtGui.QLabel()
        self.error.setWordWrap(True)
        self.error.setStyleSheet("color: #c0392b;")
        self.error.hide()
        layout.addWidget(self.error)
        self._keys = _PopupKeys(self)
        self.distance.installEventFilter(self._keys)
        self.done = False

    def show_at(self, global_pos):
        """Show just below right of the click, kept on the screen (flipped
        to the other side of the click near the right or bottom edge)."""
        self.adjustSize()
        size = self.sizeHint()
        pos = global_pos + QtCore.QPoint(16, 16)
        screen = QtGui.QApplication.screenAt(global_pos) or QtGui.QApplication.primaryScreen()
        area = screen.availableGeometry()
        if pos.x() + size.width() > area.right():
            pos.setX(global_pos.x() - 16 - size.width())
        if pos.y() + size.height() > area.bottom():
            pos.setY(global_pos.y() - 16 - size.height())
        pos.setX(max(area.left(), min(pos.x(), area.right() - size.width())))
        pos.setY(max(area.top(), min(pos.y(), area.bottom() - size.height())))
        self.move(pos)
        self.show()
        self.raise_()
        self.activateWindow()
        self.distance.setFocus()
        self.distance.selectAll()

    def set_distance(self, value):
        self.obj.Distance = value
        self.doc.recompute()
        text = feature_error(self.obj)
        self.error.setText(text)
        self.error.setVisible(bool(text))

    def finish(self, apply):
        """Apply (if valid) or cancel. Returns True if it closed."""
        if self.done:
            return True
        if apply and feature_error(self.obj):
            self.error.setText(feature_error(self.obj))
            self.error.show()
            return False
        self.done = True
        if apply:
            self.doc.commitTransaction()
            self.tool.message(f"Push/Pull: {self.obj.Distance.Value:.2f} mm applied.")
        else:
            self.doc.abortTransaction()
            self.doc.recompute()
            self.tool.message("Push/Pull: cancelled.")
        self.tool.popup_closed()
        self.hide()
        self.deleteLater()
        return True


class _PopupKeys(QtCore.QObject):
    def __init__(self, popup):
        super().__init__()
        self.popup = popup

    def eventFilter(self, watched, event):
        if event.type() == QtCore.QEvent.KeyPress:
            if event.key() in (QtCore.Qt.Key_Return, QtCore.Qt.Key_Enter):
                self.popup.finish(apply=True)
                return True
            if event.key() == QtCore.Qt.Key_Escape:
                self.popup.finish(apply=False)
                return True
        return False


class ToolPanel:
    """Task view panel while the mode is on: how to use it, snap options,
    and Close to end the mode."""

    def __init__(self, tool):
        self.tool = tool
        self.form = QtGui.QWidget()
        self.form.setWindowTitle("Push/Pull")
        layout = QtGui.QVBoxLayout(self.form)
        how = QtGui.QLabel(
            "Drag a face to push or pull it.\n"
            "Click a face to type a distance.\n"
            "Esc cancels a drag; Esc again or Close ends Push/Pull.")
        how.setWordWrap(True)
        layout.addWidget(how)
        row = QtGui.QHBoxLayout()
        self.snap = QtGui.QCheckBox("Snap to grid")
        self.snap.setChecked(distancebox.snap_enabled())
        self.grid = FreeCADGui.UiLoader().createWidget("Gui::QuantitySpinBox")
        self.grid.setProperty("unit", "mm")
        self.grid.setProperty("minimum", 0.001)
        self.grid.setProperty("maximum", 1e6)
        self.grid.setProperty("rawValue", distancebox.default_grid_step())
        row.addWidget(self.snap)
        row.addWidget(self.grid)
        layout.addLayout(row)
        self.snap.toggled.connect(self._save)
        self.grid.valueChanged.connect(self._save)
        self.info = QtGui.QLabel()
        self.info.setWordWrap(True)
        layout.addWidget(self.info)

    def _save(self, *args):
        distancebox.save_grid(self.snap.isChecked(), self.grid.property("rawValue"))

    def set_message(self, text):
        self.info.setText(text)

    def getStandardButtons(self):
        return QtGui.QDialogButtonBox.Close

    def reject(self):
        self.tool.stop()
        return True

    def accept(self):
        return self.reject()
