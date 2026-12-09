"""Push/Pull on a plain primitive changes the primitive itself.

A Part primitive that isn't in a Body is pushed or pulled by changing its
own dimensions, with the same geometry the Body path gives (the face moves
along its normal, its neighbours stay on their surfaces):

- Part::Box: a face along x, y or z changes Length, Width or Height.
- Part::Cylinder: an end changes Height; the round side changes Radius.
- Part::Cone: the side grows both radii by d / cos(half-angle), and a
  pointed cone's tip moves along the axis by d / sin(half-angle). A cone's
  flat ends take the Body path: a flat face is pushed straight out there
  (a short straight-sided step, as in SketchUp), which a cone can't hold.
  Keeping the slope instead would give a different solid from the same
  push on any other object (caught by test_primitive_headless.py).
- Part::Sphere (whole): Radius.
- Part::Torus (whole): the tube radius, Radius2.

A face on the negative side (the bottom, the -X or -Y side, a cone's tip at
the bottom) also shifts the Placement so the opposite face stays put. No
Body, no base feature copy, nothing hidden: the object stays one object,
editable in its properties (David, 2026-12-09, after a pushed box's hidden
original showed through its Body).

Everything else keeps the Body path in freehand/feature.py, which is what
makes a push/pull on an arbitrary solid parametric: other solids, a
dimension bound to an expression, a partial sphere or torus, the cut face
of a primitive with Angle < 360, anything in a PartDesign Body.

PrimitiveEdit stands in for a PushPull feature wherever the tools use one:
it has Distance (with .Value), Document, edit_error() for feature_error,
distance_function() for Up to and snapping, and base_global, the shape
before the edit, for the snapper's "does this part move" test. Setting
Distance changes the primitive; the caller's transaction makes it one undo
step, and aborting it puts the primitive back.
"""

import math

import FreeCAD
import Part

from freehand.curved import distance_to_point_function
from freehand.placement import global_placement

V = FreeCAD.Vector
X, Y, Z = V(1, 0, 0), V(0, 1, 0), V(0, 0, 1)
# A face counts as lying along a primitive's axis when its normal is this
# close (dot product) to it.
AXIS_DOT = 1 - 1e-9
# Smallest dimension a push/pull may leave, in mm.
MIN_SIZE = 1e-6


class _Quantity:
    def __init__(self, value):
        self.Value = value


def _has_expression(obj, prop):
    return any(path == prop or path == "." + prop
               for path, _ in getattr(obj, "ExpressionEngine", []) or [])


def _val(obj, prop):
    return getattr(obj, prop).Value


def _axis_face(local_face, axis):
    """+1 or -1 if local_face is flat with its normal along +-axis (sign
    from where it lies, not from the face's orientation flag), else 0."""
    if not isinstance(local_face.Surface, Part.Plane):
        return 0
    if abs(local_face.normalAt(0, 0).dot(axis)) < AXIS_DOT:
        return 0
    return 1


def _whole(obj, **angles):
    return all(abs(getattr(obj, k).Value - v) < 1e-9 for k, v in angles.items())


class _Plan:
    """How a push of distance d changes a primitive.

    change(d) -> ({property: value}, shift): the new property values and
    the move of the object's origin in its own frame, or raises ValueError
    with the reason. axis: the face's outward normal in the object's frame
    for a flat face, None for a round one."""

    def __init__(self, change, axis):
        self.change = change
        self.axis = axis


def _box_plan(obj, f):
    c = f.CenterOfMass
    for unit, prop, coord in ((X, "Length", c.x), (Y, "Width", c.y), (Z, "Height", c.z)):
        if _axis_face(f, unit):
            size = _val(obj, prop)
            low = coord < size / 2

            def change(d, prop=prop, size=size, unit=unit, low=low):
                return {prop: size + d}, (unit * -d if low else V())
            return _Plan(change, unit * (-1 if low else 1))
    return None


def _cylinder_plan(obj, f):
    h, r = _val(obj, "Height"), _val(obj, "Radius")
    if _axis_face(f, Z):
        low = f.CenterOfMass.z < h / 2
        return _Plan(lambda d: ({"Height": h + d}, Z * -d if low else V()),
                     Z * (-1 if low else 1))
    if isinstance(f.Surface, Part.Cylinder):
        return _Plan(lambda d: ({"Radius": r + d}, V()), None)
    return None


def _cone_plan(obj, f):
    h, r1, r2 = _val(obj, "Height"), _val(obj, "Radius1"), _val(obj, "Radius2")
    if isinstance(f.Surface, Part.Cone):
        alpha = math.atan2(abs(r1 - r2), h)     # half-angle
        grow = 1 / math.cos(alpha)
        if r1 > MIN_SIZE and r2 > MIN_SIZE:
            return _Plan(lambda d: ({"Radius1": r1 + d * grow, "Radius2": r2 + d * grow}, V()), None)
        # Pointed: the flat end stays, the tip moves along the axis.
        rise = 1 / math.sin(alpha)
        if r2 <= MIN_SIZE:
            return _Plan(lambda d: ({"Radius1": r1 + d * grow, "Height": h + d * rise}, V()), None)
        return _Plan(lambda d: ({"Radius2": r2 + d * grow, "Height": h + d * rise},
                                Z * (-d * rise)), None)
    return None


def _sphere_plan(obj, f):
    if not isinstance(f.Surface, Part.Sphere) or \
            not _whole(obj, Angle1=-90, Angle2=90, Angle3=360):
        return None
    r = _val(obj, "Radius")
    return _Plan(lambda d: ({"Radius": r + d}, V()), None)


def _torus_plan(obj, f):
    if not isinstance(f.Surface, Part.Toroid) or \
            not _whole(obj, Angle1=-180, Angle2=180, Angle3=360):
        return None
    big, r = _val(obj, "Radius1"), _val(obj, "Radius2")

    def change(d):
        if r + d >= big:
            raise ValueError(f"That would make the tube radius {r + d:.2f} mm, as big as "
                             f"the ring's {big:.2f} mm: the torus would close up.")
        return {"Radius2": r + d}, V()
    return _Plan(change, None)


_PLANS = {
    "Part::Box": _box_plan,
    "Part::Cylinder": _cylinder_plan,
    "Part::Cone": _cone_plan,
    "Part::Sphere": _sphere_plan,
    "Part::Torus": _torus_plan,
}


def edit_for(obj, gface, root=None, sub=None):
    """A PrimitiveEdit for pushing gface (in global coordinates) of obj, or
    None if obj isn't a plain primitive or the face doesn't map onto its
    dimensions. root and sub: the click's top-level object and sub-path, so
    a Link's copy is placed where it was clicked (freehand/placement.py)."""
    if obj is not None and hasattr(obj, "getLinkedObject"):
        # A click on a Link selects the Link itself; edit what it points to
        # (every copy follows, as Links do), placed along the click's path.
        clicked = root if root is not None else obj
        obj = obj.getLinkedObject(True)
        if obj is not None and obj.Document is not clicked.Document:
            return None     # another document: refused in push_pull_clicked
    plan_for = _PLANS.get(getattr(obj, "TypeId", None))
    if plan_for is None or gface is None:
        return None
    parent = obj.getParentGeoFeatureGroup()
    if parent is not None and parent.TypeId == "PartDesign::Body":
        return None
    gp = global_placement(obj, root, sub)
    plan = plan_for(obj, gface.transformed(gp.inverse().toMatrix()))
    if plan is None:
        return None
    props, shift = plan.change(0.0)
    if any(_has_expression(obj, p) for p in props) or \
            (_shifts(plan) and _has_expression(obj, "Placement")):
        # A bound value would be overwritten on the next recompute.
        return None
    return PrimitiveEdit(obj, plan, gface, gp)


def _shifts(plan):
    try:
        return plan.change(1.0)[1].Length > 0
    except ValueError:
        return True


class PrimitiveEdit:
    def __init__(self, obj, plan, gface, gp):
        self.target = obj
        self.Document = obj.Document
        self.plan = plan
        self.start_base = V(obj.Placement.Base)
        self.global_placement = gp
        base = obj.Shape.copy()
        base.Placement = gp
        self.base_global = base          # the shape before the edit
        self.gface = gface
        self.distance = 0.0
        self.error = ""

    def getParentGeoFeatureGroup(self):
        return self.target.getParentGeoFeatureGroup()

    @property
    def Label(self):
        return self.target.Label

    @property
    def Distance(self):
        return _Quantity(self.distance)

    @Distance.setter
    def Distance(self, value):
        d = float(getattr(value, "Value", value))
        self.distance = d
        try:
            props, shift = self.plan.change(d)
        except ValueError as e:
            self.error = str(e)
            return
        for prop, size in props.items():
            if size < MIN_SIZE:
                self.error = f"That would make the {prop} {size:.2f} mm: it must stay above 0."
                return
        self.error = ""
        obj = self.target
        for prop, size in props.items():
            setattr(obj, prop, size)
        pl = obj.Placement
        pl.Base = self.start_base + pl.Rotation.multVec(shift)
        obj.Placement = pl

    def edit_error(self):
        return self.error

    def distance_function(self):
        """(f, kind) as upto.distance_function gives for a feature: f maps a
        global point to the distance that puts the face through it."""
        if self.plan.axis is None:
            kind = type(self.gface.Surface).__name__
            return distance_to_point_function(self.base_global, self.gface), kind
        n = self.global_placement.Rotation.multVec(self.plan.axis)
        p0 = self.gface.Vertexes[0].Point
        return (lambda q: (q - p0).dot(n)), "Plane"
