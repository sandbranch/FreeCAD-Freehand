"""Move mode: press on an object and drag it; click it to type an offset.

Started by the Move command (Freehand_Move). Like Push/Pull mode
(freehand/tool.py, which provides the shared ViewTool machinery: the Qt
event filter on the 3D view, press/drag/click, Esc, the panel):

- Press on an object and drag: it slides in the plane of the face you
  grabbed (the top of a box slides it horizontally, a side face along that
  side), live, and is placed on release as one "Move" undo step.
- While dragging, the grabbed point snaps to a corner, an edge midpoint or
  a point on an edge of another object under the cursor, so a corner can be
  set exactly on another corner; the move then leaves the plane as needed.
  If the press was near a corner of the object, that corner is what is
  grabbed. Snap to grid applies to the slide when nothing else snapped.
- Click without dragging: a popup with X, Y and Z offsets opens next to the
  click, at 0; nothing moves until a value is typed. Enter applies, Esc
  cancels.

What moves is the object you'd expect to own the picked geometry: the Body
for anything inside a Body (PartDesign features never move on their own),
otherwise the object itself, never an enclosing App::Part. Its Placement is
changed (relative to its parent), so the result is an ordinary placement
edit in the tree.
"""

import FreeCAD
import FreeCADGui
import Part
from PySide import QtCore, QtGui

from freehand import distancebox
from freehand.distancebox import DistanceBox
from freehand.placement import global_placement
from freehand.tool import (ViewTool, VERTEX_SNAP_PX, _PopupKeys, _Snap,
                           _highlight, _near, show_popup_at)

# Below this, the plane is too edge-on to the camera to slide in: slide in
# the view plane instead.
MIN_PLANE_DET = 1e-3


def _chain(top, sub):
    """[(object, prefix)] from the top-level object down to the leaf named
    by sub; prefix is the sub-path that reaches that object."""
    out = [(top, "")]
    parts = sub.split(".")[:-1]
    for i in range(len(parts)):
        prefix = ".".join(parts[:i + 1]) + "."
        obj = top.getSubObject(prefix, retType=1)
        if obj is None:
            break
        out.append((obj, prefix))
    return out


def _mover(chain):
    """(object, prefix) that a press on this chain moves: the deepest object
    that isn't a PartDesign feature and has a Placement (so a Body, not its
    features; a loose solid itself; never the enclosing App::Part)."""
    for obj, prefix in reversed(chain):
        if obj.isDerivedFrom("PartDesign::Feature"):
            continue
        if hasattr(obj, "Placement"):
            return obj, prefix
    return None, None


def _global_shape(top, prefix):
    try:
        if prefix:
            return top.getSubObject(prefix)
        return top.getSubObject("") or top.Shape
    except Exception:
        return None


class _Grab:
    def __init__(self, top, sub, mover, point, normal):
        self.top = top
        self.sub = sub
        self.mover = mover
        self.point = point      # the grabbed point, global
        self.normal = normal    # normal of the slide plane, global, unit


def grab_at(view, pos):
    """What a press at viewport pos grabs, or None."""
    info = view.getObjectInfo((int(pos[0]), int(pos[1])))
    if not info or not info.get("Component"):
        return None
    doc = FreeCAD.getDocument(info["Document"])
    top = info.get("ParentObject") or doc.getObject(info["Object"])
    sub = info.get("SubName") or info["Component"]
    mover, prefix = _mover(_chain(top, sub))
    if mover is None:
        return None
    picked = FreeCAD.Vector(info["x"], info["y"], info["z"])
    element = top.getSubObject(sub)
    if isinstance(element, Part.Face):
        u, v = element.Surface.parameter(picked)
        picked = element.Surface.value(u, v)
        normal = element.normalAt(u, v)
    else:
        normal = view.getViewDirection()
    normal.normalize()
    # A corner of the object near the press is what is grabbed: the one
    # nearest the camera, since a hidden corner can project to the same
    # pixel (measured: in the isometric view a box's back bottom corner
    # lands exactly on its front top corner).
    whole = _global_shape(top, prefix)
    if whole is not None:
        look = view.getViewDirection()
        best = None
        for vx in whole.Vertexes:
            sx, sy = view.getPointOnViewport(vx.Point)
            d2 = (sx - pos[0]) ** 2 + (sy - pos[1]) ** 2
            depth = vx.Point.dot(look)
            if d2 <= VERTEX_SNAP_PX ** 2 and (best is None or depth < best[0]):
                best = (depth, vx.Point)
        if best is not None:
            picked = best[1]
    return _Grab(top, sub, mover, picked, normal)


def _plane_axes(n):
    """Two unit vectors spanning the plane with normal n: world axes when n
    is along one (so grid snapping rounds world coordinates)."""
    for axis, (u, v) in ((FreeCAD.Vector(0, 0, 1), (FreeCAD.Vector(1, 0, 0), FreeCAD.Vector(0, 1, 0))),
                         (FreeCAD.Vector(1, 0, 0), (FreeCAD.Vector(0, 1, 0), FreeCAD.Vector(0, 0, 1))),
                         (FreeCAD.Vector(0, 1, 0), (FreeCAD.Vector(1, 0, 0), FreeCAD.Vector(0, 0, 1)))):
        if abs(n.dot(axis)) > 1 - 1e-9:
            return u, v
    u = n.cross(FreeCAD.Vector(0, 0, 1))
    if u.Length < 1e-9:
        u = n.cross(FreeCAD.Vector(1, 0, 0))
    u.normalize()
    v = n.cross(u)
    v.normalize()
    return u, v


def placement_moved(mover, start_local, start_global, t):
    """mover's local Placement after moving it by t (global)."""
    parent = start_global.multiply(start_local.inverse())
    new_global = FreeCAD.Placement(t, FreeCAD.Rotation()).multiply(start_global)
    return parent.inverse().multiply(new_global)


class MoveTool(ViewTool):
    NAME = "Move"
    HOW = ("Drag an object to move it (in the plane of the face you grab).\n"
           "It snaps to corners and edges of other objects.\n"
           "Click an object to type an offset.\n"
           "Esc cancels a drag; Esc again or Close ends Move.")

    def find_target(self, pos):
        grab = grab_at(self.view, pos)
        if grab is None:
            self.message("Move: press on an object.")
        return grab

    # Dragging ----------------------------------------------------------

    def _start_drag(self, grab, press_pos):
        mover = grab.mover
        self.doc.openTransaction("Move")
        self.drag = (grab, press_pos)
        self.start_local = FreeCAD.Placement(mover.Placement)
        self.start_global = global_placement(mover, grab.top, grab.sub)
        # Everything that moves with the mover is not something to snap to.
        self.moving = set(o.Name for o in mover.InListRecursive) | {mover.Name}
        if mover.isDerivedFrom("PartDesign::Body"):
            self.moving |= set(o.Name for o in mover.Group)
        self.axes = self._slide_axes(grab)
        self.last_t = FreeCAD.Vector()

    def _slide_axes(self, grab):
        """(u, v, screen matrix): in-plane unit vectors and the pixels per mm
        each moves the grabbed point on screen."""
        p = grab.point
        for n in (grab.normal, self.view.getViewDirection()):
            u, v = _plane_axes(n)
            su = self._screen_vec(p, u)
            sv = self._screen_vec(p, v)
            det = su[0] * sv[1] - su[1] * sv[0]
            if abs(det) >= MIN_PLANE_DET * max(su[0] ** 2 + su[1] ** 2, sv[0] ** 2 + sv[1] ** 2, 1e-12):
                return u, v, su, sv, det
        return u, v, su, sv, det

    def _screen_vec(self, p, d):
        """Pixels on screen per mm along d at p, measured over about 300 px
        (viewport points are whole pixels; see PushPullTool._screen_axis)."""
        s0 = self.view.getPointOnViewport(p)
        length = 10.0
        for _ in range(3):
            s1 = self.view.getPointOnViewport(p + d * length)
            dx, dy = s1[0] - s0[0], s1[1] - s0[1]
            px = (dx * dx + dy * dy) ** 0.5
            if px < 1 or 150 <= px <= 600:
                break
            length = min(max(length * 300.0 / px, 1e-3), 1e6)
        return (dx / length, dy / length)

    def _slide(self, pos):
        """In-plane translation for the mouse at pos."""
        grab, origin = self.drag
        u, v, su, sv, det = self.axes
        dx, dy = pos[0] - origin[0], pos[1] - origin[1]
        if abs(det) < 1e-12:
            return FreeCAD.Vector()
        a = (dx * sv[1] - dy * sv[0]) / det
        b = (su[0] * dy - su[1] * dx) / det
        if distancebox.snap_enabled():
            g = distancebox.default_grid_step()
            a = distancebox.snap_value(a, g)
            b = distancebox.snap_value(b, g)
        return u * a + v * b

    def _snap(self, pos):
        """(point, _Snap) under the cursor to put the grabbed point on, or
        (None, None): a corner or edge midpoint within VERTEX_SNAP_PX, else
        the nearest point of an edge under the cursor."""
        try:
            infos = self.view.getObjectsInfo((int(pos[0]), int(pos[1]))) or []
        except Exception:
            return None, None
        look = self.view.getViewDirection()
        hits = []
        for info in infos:
            doc = FreeCAD.getDocument(info["Document"])
            top = info.get("ParentObject") or doc.getObject(info["Object"])
            sub = info.get("SubName") or info.get("Component", "")
            if top is None or not sub:
                continue
            names = set(o.Name for o, _ in _chain(top, sub))
            leaf = doc.getObject(info["Object"])
            if leaf is not None:
                names.add(leaf.Name)
            if names & self.moving:
                continue
            try:
                shape = top.getSubObject(sub)
            except Exception:
                continue
            if not isinstance(shape, (Part.Vertex, Part.Edge, Part.Face)):
                continue
            point = FreeCAD.Vector(info["x"], info["y"], info["z"])
            hits.append((point.dot(look), top, sub, shape, point))
        if not hits:
            return None, None
        front = min(h[0] for h in hits)
        tol = VERTEX_SNAP_PX / max(self._px_per_mm_side(), 1e-9)
        hits = [h for h in hits if h[0] <= front + tol]

        def near(p):
            sx, sy = self.view.getPointOnViewport(p)
            return (sx - pos[0]) ** 2 + (sy - pos[1]) ** 2 <= VERTEX_SNAP_PX ** 2

        for _, top, sub, shape, _ in hits:
            for vx in shape.Vertexes:
                if near(vx.Point):
                    label = f"{self._label(top, sub)} corner"
                    return vx.Point, _Snap(0, label, top, sub)
        for _, top, sub, shape, point in hits:
            if isinstance(shape, Part.Edge):
                mid = shape.valueAt((shape.FirstParameter + shape.LastParameter) / 2)
                if near(mid) and not shape.isClosed():
                    return mid, _Snap(0, f"{self._label(top, sub)} midpoint", top, sub)
        for _, top, sub, shape, point in hits:
            if isinstance(shape, Part.Edge):
                q = shape.Curve.value(shape.Curve.parameter(point))
                return q, _Snap(0, f"{self._label(top, sub)}", top, sub)
        return None, None

    def _px_per_mm_side(self):
        u, v, su, sv, det = self.axes
        return max((su[0] ** 2 + su[1] ** 2) ** 0.5, (sv[0] ** 2 + sv[1] ** 2) ** 0.5)

    def _label(self, top, sub):
        parts = sub.split(".")
        if len(parts) > 1:
            leaf = top.getSubObject(".".join(parts[:-1]) + ".", retType=1)
            if leaf is not None:
                return f"{leaf.Label}.{parts[-1]}"
        return f"{top.Label}.{sub}"

    def translation(self, pos):
        """(translation, snap) for the mouse at viewport pos."""
        grab = self.drag[0]
        target, snap = self._snap(pos)
        if target is not None:
            return target - grab.point, snap
        return self._slide(pos), None

    def _apply_pending(self):
        if self.drag is None or self._pending is None:
            return
        pos, self._pending = self._pending, None
        t, snap = self.translation(pos)
        self.last_snap = snap
        self._move_to(t)
        _highlight(snap)
        text = "Move: " + _fmt(t)
        near = _fmt(t)
        if snap is not None:
            text += f", onto {snap.label}"
            near += f"\nonto {snap.label}"
        self.message(text)
        self.readout.show_at(near, pos)

    def _move_to(self, t):
        mover = self.drag[0].mover
        self.last_t = t
        mover.Placement = placement_moved(mover, self.start_local, self.start_global, t)
        self.doc.recompute()

    def _end_drag(self, apply):
        grab = self.drag[0]
        t = self.last_t
        snap, self.last_snap = self.last_snap, None
        self.drag = None
        _highlight(None)
        if apply and t.Length > 1e-9:
            self.doc.commitTransaction()
            self.message(f"Move: {grab.mover.Label} moved {_fmt(t)}" + (
                f", onto {snap.label}." if snap is not None else "."))
        else:
            self.doc.abortTransaction()
            self.doc.recompute()
            if apply:
                self.message("Move: nothing changed.")

    # Click popup -------------------------------------------------------

    def _open_popup(self, grab):
        self.popup = MovePopup(self, grab)
        self.popup.show_at(self.last_global_pos or QtGui.QCursor.pos())


def _fmt(t):
    return "(" + ", ".join(f"{c:.2f}" for c in (t.x, t.y, t.z)) + ") mm"


class MovePopup(QtGui.QFrame):
    """X, Y and Z offsets next to a clicked object. Opens at 0 and opens the
    "Move" transaction only when an offset is typed; all back to 0 aborts
    it again."""

    def __init__(self, tool, grab):
        super().__init__(FreeCADGui.getMainWindow(),
                         QtCore.Qt.Tool | QtCore.Qt.FramelessWindowHint)
        self.tool = tool
        self.grab = grab
        self.mover = grab.mover
        self.doc = tool.doc
        self.start_local = FreeCAD.Placement(self.mover.Placement)
        self.start_global = global_placement(self.mover, grab.top, grab.sub)
        self.open = False       # transaction open
        self.applied = [0.0, 0.0, 0.0]  # offsets last shown (snap stepping)
        self.done = False
        self.setFrameShape(QtGui.QFrame.StyledPanel)
        layout = QtGui.QVBoxLayout(self)
        layout.setContentsMargins(6, 6, 6, 6)
        layout.addWidget(QtGui.QLabel(
            f"<b>Move</b> {self.mover.Label}  Enter applies, Esc cancels"))
        grid = QtGui.QGridLayout()
        self.boxes = []
        self._keys = _PopupKeys(self)
        for i, name in enumerate("XYZ"):
            box = DistanceBox(0.0, lambda value: self.set_offset(),
                              lambda i=i: self.applied[i])
            box.widget.installEventFilter(self._keys)
            grid.addWidget(QtGui.QLabel(name), i, 0)
            grid.addWidget(box.widget, i, 1)
            self.boxes.append(box)
        layout.addLayout(grid)
        self.distance = self.boxes[0].widget   # focused first (and by tests)

    def offset(self):
        return FreeCAD.Vector(*(b.widget.property("rawValue") for b in self.boxes))

    def show_at(self, global_pos):
        show_popup_at(self, global_pos)
        self.distance.setFocus()
        self.distance.selectAll()

    def set_offset(self):
        t = self.offset()
        self.applied = [t.x, t.y, t.z]
        if t.Length < 1e-9:
            if self.open:
                self.open = False
                self.doc.abortTransaction()
                self.doc.recompute()
            return
        if not self.open:
            self.doc.openTransaction("Move")
            self.open = True
        self.mover.Placement = placement_moved(self.mover, self.start_local,
                                               self.start_global, t)
        self.doc.recompute()

    def finish(self, apply):
        if self.done:
            return True
        self.done = True
        if not self.open:
            self.tool.message("Move: nothing changed.")
        elif apply:
            self.doc.commitTransaction()
            self.tool.message(f"Move: {self.mover.Label} moved {_fmt(self.offset())}.")
        else:
            self.doc.abortTransaction()
            self.doc.recompute()
            self.tool.message("Move: cancelled.")
        self.tool.popup_closed()
        self.hide()
        self.deleteLater()
        return True
