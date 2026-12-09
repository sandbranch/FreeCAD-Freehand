"""Push/Pull mode: click or drag faces directly in the 3D view.

Started by the Push/Pull command when no face is selected. While it is on:

- Press on a face and drag: the face follows the mouse along its normal
  (live preview: the feature itself is recomputed, as in the task panel)
  and is applied on release, as one undo step. No popup.
- While dragging, the distance snaps to geometry under the cursor (see
  "Snapping" below), then to the grid if Snap to grid is on.
- Click a face without dragging: a small distance box opens next to the
  cursor, at 0, and nothing moves until a distance is typed. Typing or
  stepping previews live; Enter applies, Esc cancels. Clicking another
  face applies it (if valid) and starts the next one.
- Esc while dragging cancels that drag; Esc otherwise, or Close in the
  task view, ends the mode.

Snapping while dragging (SketchUp's inference, applied to push/pull):
whatever is under the cursor is tried as an Up to target (freehand/upto.py),
so the face lands flush with a corner, a parallel edge or face, or for a
round face a coaxial circle or cylinder. Only the front-most object under
the cursor counts, and on it a corner near the cursor wins over an edge,
an edge over a face. A face only snaps when the flush distance is within
a few pixels of where the mouse is, or dragging across a big parallel
face would be stuck to it. The dragged object's own geometry counts only
where it doesn't move with the drag (checked against the shape before
the push/pull). The snapped element is highlighted (preselection) and
named in the panel. Snap to grid (freehand/distancebox.py) applies when
nothing is snapped: the distance is rounded to the nearest grid line.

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

from freehand import distancebox, upto
from freehand.curved import is_supported_curved
from freehand.distancebox import DistanceBox, feature_error
from freehand.feature import push_pull_clicked
from freehand.placement import global_placement
from freehand.primitive import edit_for

# Distance a drag's feature is created with before the first move, in mm
# (immediately replaced by the dragged distance; must not be zero).
DEFAULT_DISTANCE = 5.0
# Mouse movement, in pixels, before a press becomes a drag.
DRAG_THRESHOLD = 4
# Below this many pixels per mm along the normal, drag by moving up instead.
MIN_PIXELS_PER_MM = 0.05
# When a mm along the normal shows as less than this fraction of a mm
# sideways (the face points within about 75 degrees of the camera), the
# drag uses the sideways scale. Measured: a cylinder side facing the camera
# showed 0.08 px per mm along its normal against 8 px per mm sideways, so a
# 24 px mouse move became a 305 mm push.
FORESHORTENED = 0.25
# Below this fraction the normal's screen direction is noise (the same drag
# pushed +3 on 26.3 and -3 on 1.1.4), so moving up the screen pushes.
FACING = 0.1
# A corner snaps when the cursor is within this many pixels of it.
VERTEX_SNAP_PX = 10
# A face snaps when its flush distance is within this many pixels of the
# mouse's own distance along the drag.
FACE_SNAP_PX = 12

_active_tool = None


def active_tool():
    return _active_tool


def _supported(face):
    return isinstance(face, Part.Face) and (
        isinstance(face.Surface, Part.Plane) or is_supported_curved(face))


class _Target:
    """A face under the mouse: what make_push_pull needs, plus the picked
    point and the outward normal there, in global coordinates."""

    def __init__(self, base, face, point, normal, gface=None):
        self.base = base        # object to push-pull (the leaf feature)
        self.face = face        # face as the Push/Pull command reads it
        self.point = point      # global
        self.normal = normal    # global, unit, pointing out of the material
        self.gface = gface      # the face in global coordinates
        self.top = None         # the clicked top-level object and the
        self.sub = None         # sub-path below it, when known


def continued_feature(target):
    """The Push/Pull feature to continue instead of adding a new one, or
    None: the face being pushed is the face the Body's newest Push/Pull
    moved (every sample point of it is at that feature's distance from the
    face it started from). So dragging the same face again changes that
    feature rather than piling up a new one per drag (David, 2026-12-09,
    with a tree of 30 PushPulls after some dragging)."""
    obj = target.base
    linked = obj.getLinkedObject(True) if obj is not None else None
    if linked is not None and linked is not obj:
        # A copy through a Link or array element: its Body's newest
        # feature (see feature.push_pull_clicked).
        obj = linked.Tip if linked.TypeId == "PartDesign::Body" else linked
    if target.gface is None or type(getattr(obj, "Proxy", None)).__name__ != "PushPullFeature":
        return None
    body = obj.getParentGeoFeatureGroup()
    if body is None or body.Tip is not obj or feature_error(obj):
        return None
    found = upto.distance_function(obj, target.top, target.sub)
    points = upto.sample_points(target.gface)
    if found is None or not points:
        return None
    f, _ = found
    d = obj.Distance.Value
    if all(abs(f(q) - d) <= 1e-6 for q in points):
        return obj
    return None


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
    target = _Target(base, face, point, normal, gface)
    target.top, target.sub = top, sub     # the click's path (placement.py)
    return target


class _Snap:
    def __init__(self, distance, label, obj, sub):
        self.distance = distance
        self.label = label      # for the panel, e.g. "Boss.Vertex2"
        self.obj = obj          # top-level object and sub-path to highlight
        self.sub = sub


def _highlight(snap):
    """Show the snapped element as FreeCAD's preselection (the hover
    highlight). The view sees no mouse moves during a drag (the tool takes
    them), so its own preselection would not follow the cursor anyway."""
    try:
        FreeCADGui.Selection.clearPreselection()
        if snap is not None:
            FreeCADGui.Selection.setPreselection(snap.obj, snap.sub)
    except Exception:
        pass


def _near(p, points, tol=1e-6):
    return any(p.distanceToPoint(q) <= tol for q in points)


class _Snapper:
    """Finds what a drag snaps to: see the module docstring."""

    def __init__(self, tool, obj, target):
        self.tool = tool
        self.view = tool.view
        # The dragged feature comes and goes during a drag (none at 0), and
        # a loose solid gets a new wrapper Body each time; the source and
        # its own Body (if it was in one) stay.
        self.source = target.base
        self.source_body = target.base.getParentGeoFeatureGroup()
        self.body = obj.getParentGeoFeatureGroup()
        self.found = upto.distance_function(obj, target.top, target.sub)
        # The dragged object's shape before this push/pull, in global
        # coordinates: its geometry that is still there is not moving.
        if hasattr(obj, "base_global"):
            base = obj.base_global      # a primitive edit (freehand/primitive.py)
        else:
            base = obj.BaseFeature.Shape.copy() if obj.BaseFeature is not None else None
        if base is not None and self.body is not None and not hasattr(obj, "base_global"):
            try:
                frame = global_placement(self.body, target.top, target.sub)
            except Exception:
                frame = global_placement(self.body)
            base.Placement = frame.multiply(base.Placement)
        self.base = base
        self.base_points = [v.Point for v in base.Vertexes] if base is not None else []

    def _own(self, top):
        """True if top is the dragged object, or shows it: a Link copy of it
        moves with the drag too (every copy follows, see
        feature.push_pull_clicked). Measured before this: a drag on a Link
        copy snapped to that copy's own moving face and never moved."""
        tops = [top]
        if top.TypeId == "App::Link" or hasattr(top, "getLinkedObject"):
            linked = top.getLinkedObject(True)
            if linked is not None and linked is not top:
                tops.append(linked)
        obj = self.tool.drag_obj
        own = [self.source, self.source_body]
        if obj is not None:
            own += [obj, obj.getParentGeoFeatureGroup()]
            if hasattr(obj, "target"):      # a primitive edit
                own.append(obj.target)
        return any(t is o for t in tops for o in own if o is not None)

    def _static(self, shape):
        """True if shape (part of the dragged object) doesn't move with the
        drag: it is also part of the shape before the push/pull."""
        if self.base is None:
            return False
        if not all(_near(v.Point, self.base_points) for v in shape.Vertexes):
            return False
        if isinstance(shape, Part.Vertex):
            return True
        points = upto.sample_points(shape) or []
        step = max(1, len(points) // 5)
        return all(self.base.distToShape(Part.Vertex(q))[0] <= 1e-6
                   for q in points[::step])

    def _hits(self, pos):
        """(top, sub, shape) for what is visible under pos, front to back,
        without the parts of the dragged object that move with it.

        Visible means at the depth of the nearest pick, the dragged
        object's moving faces included: they hide what is behind them, so
        a hidden corner of the dragged solid (measured: its bottom corner,
        behind its own moving faces) can't be snapped to."""
        try:
            infos = self.view.getObjectsInfo((int(pos[0]), int(pos[1]))) or []
        except Exception:
            return []
        if not infos:
            return []
        look = self.view.getViewDirection()
        depth = [FreeCAD.Vector(i["x"], i["y"], i["z"]).dot(look) for i in infos]
        # A few pixels' worth of depth, so edges and corners picked just
        # beside the visible face still count.
        tol = VERTEX_SNAP_PX / self.tool._side_pixels_per_mm()
        front = min(depth)
        hits = []
        seen = set()
        for info, dep in zip(infos, depth):
            if dep > front + tol:
                continue
            doc = FreeCAD.getDocument(info["Document"])
            top = info.get("ParentObject") or doc.getObject(info["Object"])
            sub = info.get("SubName") or info.get("Component", "")
            if top is None or not sub or (top.Name, sub) in seen:
                continue
            seen.add((top.Name, sub))
            try:
                shape = top.getSubObject(sub)
            except Exception:
                continue
            if not isinstance(shape, (Part.Vertex, Part.Edge, Part.Face)):
                continue
            if self._own(top) and not self._static(shape):
                continue
            hits.append((top, sub, shape))
        return hits

    def _label(self, top, sub):
        parts = sub.split(".")
        if len(parts) > 1:
            leaf = top.getSubObject(".".join(parts[:-1]) + ".", retType=1)
            if leaf is not None:
                return f"{leaf.Label}.{parts[-1]}"
        return f"{top.Label}.{sub}"

    def _try(self, top, sub, shape):
        d, _ = upto.distance_to(self.found, shape)
        if d is None:
            return None
        return _Snap(d, self._label(top, sub), top, sub)

    def _vertex_sub(self, top, sub, point):
        """Sub-path of the vertex of top at point (for highlighting)."""
        prefix = sub.rsplit(".", 1)[0] + "." if "." in sub else ""
        try:
            whole = top.getSubObject(prefix) if prefix else top.Shape
        except Exception:
            return None
        for i, v in enumerate(whole.Vertexes):
            if v.Point.distanceToPoint(point) <= 1e-6:
                return f"{prefix}Vertex{i + 1}"
        return None

    def find(self, pos, raw):
        """The snap for the mouse at viewport pos, whose own distance along
        the drag is raw, or None."""
        if self.found is None:
            return None
        hits = self._hits(pos)
        if not hits:
            return None
        # Corners near the cursor: every corner of what is under it (Coin
        # picks a vertex or edge only within a pixel or two, so relying on
        # those alone made corner snapping hit and miss; measured).
        seen = []
        for top, sub, shape in hits:
            for v in shape.Vertexes:
                if _near(v.Point, seen):
                    continue
                seen.append(v.Point)
                sx, sy = self.view.getPointOnViewport(v.Point)
                if (sx - pos[0]) ** 2 + (sy - pos[1]) ** 2 > VERTEX_SNAP_PX ** 2:
                    continue
                vsub = sub if isinstance(shape, Part.Vertex) else \
                    self._vertex_sub(top, sub, v.Point)
                if vsub is None or (self._own(top) and not self._static(v)):
                    continue
                snap = self._try(top, vsub, v)
                if snap is not None:
                    return snap
        for top, sub, shape in hits:
            if isinstance(shape, Part.Edge):
                snap = self._try(top, sub, shape)
                if snap is not None:
                    return snap
        ppm = self.tool.pixels_per_mm_along_drag()
        for top, sub, shape in hits:
            if isinstance(shape, Part.Face):
                snap = self._try(top, sub, shape)
                if snap is not None and abs(snap.distance - raw) * ppm <= FACE_SNAP_PX:
                    return snap
        return None


class ViewTool:
    """A mode that takes left presses in the 3D view: press and drag to
    act, click (no drag) to open a popup for typed values, Esc to cancel a
    drag or end the mode. Subclasses (PushPullTool, freehand.move.MoveTool)
    provide NAME, HOW (the panel's instructions) and:

      find_target(pos)        what a press at pos grabs, or None
      _start_drag(target, p0) begin a drag (may set self.press = None to refuse)
      _apply_pending()        show the drag for self._pending (a viewport pos)
      _end_drag(apply)        commit or cancel the drag
      _open_popup(target)     open the click popup (sets self.popup)
    """

    NAME = ""
    HOW = ""

    def __init__(self, doc):
        global _active_tool
        self.doc = doc
        self.view = FreeCADGui.getDocument(doc.Name).ActiveView
        self.press = None       # (pos, target) of a press
        self.drag = None        # set by _start_drag while dragging
        self.popup = None
        self._pending = None    # latest drag position not yet applied
        self.last_global_pos = None
        self.last_snap = None   # what the current drag snapped to
        self.widget = self.view.graphicsView().viewport()
        self._filter = _ViewFilter(self)
        self.widget.installEventFilter(self._filter)
        self.view.graphicsView().installEventFilter(self._filter)
        self.readout = Readout(self.widget)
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
        self.readout.hide()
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
        """Press: remember it if it grabs something. Returns True if the
        event is ours (so FreeCAD must not also select or navigate)."""
        self._close_popup()
        target = self.find_target(pos)
        if target is None:
            return False
        self.press = (pos, target)
        return True

    def mouse_move(self, pos):
        if self.drag is not None:
            self._pending = pos
            QtCore.QTimer.singleShot(0, self._apply_pending)
            return True
        if self.press is None:
            return False
        p0, target = self.press
        if abs(pos[0] - p0[0]) + abs(pos[1] - p0[1]) < DRAG_THRESHOLD:
            return True
        self._start_drag(target, p0)
        if self.drag is None:
            return True
        self._pending = pos
        self._apply_pending()
        return True

    def mouse_up(self, pos):
        if self.drag is not None:
            self._pending = pos
            self._apply_pending()
            self._end_drag(apply=True)
            self.readout.hide()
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
            self.readout.hide()
            self.press = None
            self.message(f"{self.NAME}: drag cancelled.")
        elif self.popup is not None:
            self.popup.finish(apply=False)
        else:
            self.stop()
            FreeCADGui.Control.closeDialog()

    def popup_closed(self):
        self.popup = None

    def message(self, text):
        self.panel.set_message(text)
        try:
            FreeCADGui.getMainWindow().statusBar().showMessage(text, 4000)
        except Exception:
            pass


class PushPullTool(ViewTool):
    NAME = "Push/Pull"
    HOW = ("Drag a face to push or pull it.\n"
           "Click a face to type a distance.\n"
           "Esc cancels a drag; Esc again or Close ends Push/Pull.")

    def __init__(self, doc):
        self.drag_obj = None    # the dragged feature; None while at 0
        self.continued = None   # the feature a drag continues, if any
        self.base_distance = 0.0
        super().__init__(doc)

    def find_target(self, pos):
        target = target_at(self.view, pos)
        if target is None:
            self.message("Push/Pull: press on a flat, cylindrical, conical, "
                         "spherical or toroidal face.")
        return target

    # Dragging ----------------------------------------------------------

    def _create(self, target, distance):
        """Start the push/pull of target at distance, in a new "Push/Pull"
        transaction: a plain Box or Cylinder is edited itself
        (freehand/primitive.py), anything else gets a PushPull feature.
        Returns (obj, error)."""
        self.doc.openTransaction("Push/Pull")
        edit = edit_for(target.base, target.gface, target.top, target.sub) \
            if target.gface is not None else None
        if edit is not None:
            edit.Distance = distance
            self.doc.recompute()
            return edit, None
        try:
            obj = push_pull_clicked(self.doc, target.base, target.face, distance,
                                    target.gface, target.top, target.sub)
            self.doc.recompute()
        except ValueError as e:
            self.doc.abortTransaction()
            return None, str(e)
        return obj, None

    def _start_drag(self, target, press_pos):
        cont = continued_feature(target)
        if cont is not None:
            # Dragging the face the newest Push/Pull moved: change that one.
            self.doc.openTransaction("Push/Pull")
            obj = cont
            self.base_distance = cont.Distance.Value
        else:
            obj, error = self._create(target, DEFAULT_DISTANCE)
            if obj is None:
                self.message(f"Push/Pull: {error}")
                self.press = None
                return
            self.base_distance = 0.0
        self.continued = cont
        v = self.view
        p = target.point
        n = target.normal
        axis = self._screen_axis(p, n)
        self.ppm = (axis[0] ** 2 + axis[1] ** 2) ** 0.5
        self.drag = (target, axis, press_pos)
        self.drag_obj = obj
        self.snapper = _Snapper(self, obj, target)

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
        """(distance, snap): the distance for the mouse at viewport pos, and
        what it snapped to (a _Snap) or None."""
        # Distances here are the feature's whole distance: when continuing
        # a feature, the drag adds to what it had (snapping and the grid
        # work on the whole, so the face lands flush or on a grid line).
        raw = self.base_distance + self._raw_distance(pos)
        snap = self.snapper.find(pos, raw)
        if snap is not None:
            return snap.distance, snap
        if distancebox.snap_enabled():
            return distancebox.snap_value(raw, distancebox.default_grid_step()), None
        return raw, None

    def _raw_distance(self, pos):
        _, axis, origin = self.drag
        dx, dy = pos[0] - origin[0], pos[1] - origin[1]
        length = (axis[0] ** 2 + axis[1] ** 2) ** 0.5
        if not self._foreshortened():
            return (dx * axis[0] + dy * axis[1]) / (length * length)
        # The normal points (nearly) at the camera: a true projection would
        # turn a few pixels into metres. Move along the normal's screen
        # direction at the sideways scale, or, when it points straight at
        # the camera, up the screen pushes (viewport y grows upwards).
        side = self._side_pixels_per_mm()
        if length >= max(MIN_PIXELS_PER_MM, FACING * side):
            ux, uy = axis[0] / length, axis[1] / length
        else:
            ux, uy = 0.0, 1.0
        return (dx * ux + dy * uy) / side

    def _foreshortened(self):
        return self.ppm < max(MIN_PIXELS_PER_MM, FORESHORTENED * self._side_pixels_per_mm())

    def pixels_per_mm_along_drag(self):
        if not self._foreshortened():
            return self.ppm
        return self._side_pixels_per_mm()

    def _pixels_per_mm(self):
        return self._side_pixels_per_mm()

    def _side_pixels_per_mm(self):
        """Screen pixels per mm sideways at the dragged point."""
        target = self.drag[0]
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
        pos, self._pending = self._pending, None
        d, snap = self._drag_distance(pos)
        self.last_snap = snap
        obj = self._set_drag_distance(d)
        _highlight(snap)
        text = f"Push/Pull: {d:.2f} mm"
        near = f"{d:.2f} mm"
        if snap is not None:
            text += f", flush with {snap.label}"
            near += f"\nflush with {snap.label}"
        self.readout.show_at(near, pos)
        if obj is not None and feature_error(obj):
            text += f"  ({feature_error(obj)})"
        self.message(text)

    def _set_drag_distance(self, d):
        """Show the drag at distance d. At 0 there is no feature: a zero
        push/pull is an error, and an invalid feature keeps showing its last
        good shape, so the face jumped to the creation distance whenever a
        drag rounded to 0 (David saw it at the start of every drag with Snap
        to grid on; measured: the first 18 px of a drag on a 1 mm grid).
        Leaving 0 creates the feature again."""
        obj = self.drag_obj
        if self.continued is not None:
            if obj.Distance.Value != d:
                obj.Distance = d    # 0 is fine here: the shape passes through
                self.doc.recompute()
            return obj
        if abs(d) < 1e-9:
            if obj is not None:
                self.drag_obj = None
                self.doc.abortTransaction()
                self.doc.recompute()
            return None
        if obj is None:
            obj, error = self._create(self.drag[0], d)
            if obj is None:
                self.message(f"Push/Pull: {error}")
                return None
            self.drag_obj = obj
        elif obj.Distance.Value != d:
            obj.Distance = d
            self.doc.recompute()
        return obj

    def _end_drag(self, apply):
        obj = self.drag_obj
        self.drag = None
        self.drag_obj = None
        snap, self.last_snap = self.last_snap, None
        _highlight(None)
        if obj is None:
            # Released (or cancelled) at 0: nothing was made.
            self.message("Push/Pull: nothing changed.")
            return
        error = feature_error(obj) if apply else "cancelled"
        if self.continued is not None and apply and not error:
            if abs(obj.Distance.Value - self.base_distance) < 1e-9:
                self.doc.abortTransaction()
                self.message("Push/Pull: nothing changed.")
                return
            if abs(obj.Distance.Value) < 1e-9:
                # Dragged back to where the face started: the feature does
                # nothing now, so take it out (same undo step).
                self._remove_feature(obj)
                self.doc.commitTransaction()
                self.message("Push/Pull: back to the start; removed.")
                return
        if apply and not error:
            self.doc.commitTransaction()
            self.message(f"Push/Pull: {obj.Distance.Value:.2f} mm applied" + (
                f", flush with {snap.label}." if snap is not None else "."))
        else:
            self.doc.abortTransaction()
            self.doc.recompute()
            if apply:
                self.message(f"Push/Pull not applied: {error}")

    def _remove_feature(self, obj):
        body = obj.getParentGeoFeatureGroup()
        prev = obj.BaseFeature
        if body is not None:
            body.removeObject(obj)
            if body.Tip is None and prev is not None and prev in body.Group:
                body.Tip = prev
        self.doc.removeObject(obj.Name)
        if prev is not None and prev.ViewObject is not None and body is not None \
                and body.Tip is prev:
            prev.ViewObject.Visibility = True
        self.doc.recompute()

    # Click popup -------------------------------------------------------

    def _open_popup(self, target):
        # Nothing is created yet: the face stays put until a distance is
        # typed (David, 2026-12-09: a click must not move the face).
        self.popup = DistancePopup(self, target)
        self.popup.show_at(self.last_global_pos or QtGui.QCursor.pos())



class Readout(QtGui.QLabel):
    """The drag's distance, shown next to the cursor in the 3D view (the
    task panel says it too, but that is not where you look mid-drag). A
    child of the view's OpenGL widget, so it never takes focus or events
    away from the drag."""

    OFFSET = 18     # px right of and below the cursor

    def __init__(self, widget):
        super().__init__(widget)
        self.setAttribute(QtCore.Qt.WA_TransparentForMouseEvents)
        self.setStyleSheet(
            "QLabel { background: rgba(255, 255, 255, 225); color: #1f2d3d;"
            " border: 1px solid #8a9bb0; border-radius: 3px; padding: 2px 6px; }")
        self.hide()

    def show_at(self, text, pos):
        """Show text next to Coin viewport position pos."""
        w = self.parentWidget()
        dpr = w.devicePixelRatioF()
        x, y = pos[0] / dpr + self.OFFSET, w.height() - pos[1] / dpr + self.OFFSET
        self.setText(text)
        self.adjustSize()
        # Keep it inside the view: flip to the other side near an edge.
        if x + self.width() > w.width():
            x -= self.width() + 2 * self.OFFSET
        if y + self.height() > w.height():
            y -= self.height() + 2 * self.OFFSET
        self.move(int(max(0, x)), int(max(0, y)))
        self.show()
        self.raise_()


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
            # Qt sends this instead of the second press of a double click.
            # If the first click opened a popup, keep it (and don't let
            # FreeCAD start editing the object). Otherwise it is a press:
            # a click soon after an earlier one (a quick click after a
            # drag) arrives this way, and was lost before (measured in the
            # GUI test, about 1 run in 10).
            if tool.popup is not None or tool.tracking():
                return True
            tool.last_global_pos = tool.widget.mapToGlobal(_event_pos(event).toPoint())
            return bool(tool.mouse_down(tool.to_viewport(_event_pos(event))))
        return False


def show_popup_at(popup, global_pos):
    """Show popup just below right of the click, kept on the screen
    (flipped to the other side of the click near the right or bottom
    edge)."""
    popup.adjustSize()
    size = popup.sizeHint()
    pos = global_pos + QtCore.QPoint(16, 16)
    screen = QtGui.QApplication.screenAt(global_pos) or QtGui.QApplication.primaryScreen()
    area = screen.availableGeometry()
    if pos.x() + size.width() > area.right():
        pos.setX(global_pos.x() - 16 - size.width())
    if pos.y() + size.height() > area.bottom():
        pos.setY(global_pos.y() - 16 - size.height())
    pos.setX(max(area.left(), min(pos.x(), area.right() - size.width())))
    pos.setY(max(area.top(), min(pos.y(), area.bottom() - size.height())))
    popup.move(pos)
    popup.show()
    popup.raise_()
    popup.activateWindow()


class DistancePopup(QtGui.QFrame):
    """The small distance box next to a clicked face. It opens at 0 and
    creates the feature only when a non-zero distance is typed, so a click
    on its own changes nothing; back to 0 removes it again."""

    def __init__(self, tool, target):
        super().__init__(FreeCADGui.getMainWindow(),
                         QtCore.Qt.Tool | QtCore.Qt.FramelessWindowHint)
        self.tool = tool
        self.target = target
        # Clicking the face the newest Push/Pull moved: the typed distance
        # is added to that feature instead of making a new one.
        self.continued = continued_feature(target)
        self.base_distance = self.continued.Distance.Value if self.continued else 0.0
        self.obj = None
        self.doc = tool.doc
        self.setFrameShape(QtGui.QFrame.StyledPanel)
        layout = QtGui.QVBoxLayout(self)
        layout.setContentsMargins(6, 6, 6, 6)
        title = QtGui.QLabel("<b>Push/Pull</b>  Enter applies, Esc cancels")
        layout.addWidget(title)
        self.box = DistanceBox(0.0, self.set_distance, self.current)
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

    def current(self):
        return self.obj.Distance.Value if self.obj is not None else 0.0

    def show_at(self, global_pos):
        show_popup_at(self, global_pos)
        self.distance.setFocus()
        self.distance.selectAll()

    def _show_error(self, text):
        self.error.setText(text)
        self.error.setVisible(bool(text))

    def set_distance(self, value):
        if self.continued is not None:
            if abs(value) < 1e-9:
                if self.obj is not None:
                    self.obj = None
                    self.doc.abortTransaction()
                    self.doc.recompute()
                self._show_error("")
                return
            if self.obj is None:
                self.doc.openTransaction("Push/Pull")
                self.obj = self.continued
            self.obj.Distance = self.base_distance + value
            self.doc.recompute()
            self._show_error(feature_error(self.obj))
            return
        if abs(value) < 1e-9:
            # Back to nothing: take the feature away again.
            if self.obj is not None:
                self.obj = None
                self.doc.abortTransaction()
                self.doc.recompute()
            self._show_error("")
            return
        if self.obj is None:
            self.obj, error = self.tool._create(self.target, value)
            if self.obj is None:
                self._show_error(error)
                return
        else:
            self.obj.Distance = value
            self.doc.recompute()
        self._show_error(feature_error(self.obj))

    def finish(self, apply):
        """Apply (if valid) or cancel. Returns True if it closed."""
        if self.done:
            return True
        if apply and self.obj is not None and feature_error(self.obj):
            self._show_error(feature_error(self.obj))
            return False
        self.done = True
        if self.obj is None:
            self.tool.message("Push/Pull: nothing changed.")
        elif apply and self.continued is not None and abs(self.obj.Distance.Value) < 1e-9:
            self.tool._remove_feature(self.obj)
            self.doc.commitTransaction()
            self.tool.message("Push/Pull: back to the start; removed.")
        elif apply:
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
        self.form.setWindowTitle(tool.NAME)
        layout = QtGui.QVBoxLayout(self.form)
        how = QtGui.QLabel(tool.HOW)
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
