"""Push/Pull on a plain primitive changes the primitive itself.

A Part::Box or Part::Cylinder that isn't in a Body is pushed or pulled by
changing its own dimension: the top of a box changes Height, a side changes
Length or Width, the round side of a cylinder changes Radius. A face on the
negative side (the bottom, the -X or -Y side) also shifts the Placement so
the opposite face stays put. No Body, no base feature copy, nothing hidden:
the box stays one object, editable in its properties (David, 2026-12-09,
after a pushed box's hidden original showed through its Body).

Everything else keeps the Body path in freehand/feature.py, which is what
makes a push/pull on an arbitrary solid parametric.

PrimitiveEdit stands in for a PushPull feature wherever the tools use one:
it has Distance (with .Value), Document, edit_error() for feature_error,
distance_function() for Up to and snapping, and base_global, the shape
before the edit, for the snapper's "does this part move" test. Setting
Distance changes the primitive; the caller's transaction makes it one undo
step, and aborting it puts the primitive back.
"""

import FreeCAD
import Part

# A face counts as lying along a primitive's axis when its normal is this
# close (dot product) to it.
AXIS_DOT = 1 - 1e-9
# Smallest dimension a push/pull may leave, in mm.
MIN_SIZE = 1e-6


def _negative(axis):
    """True for an outward axis along -X, -Y or -Z (unit axes only)."""
    return axis is not None and axis.x + axis.y + axis.z < 0


class _Quantity:
    def __init__(self, value):
        self.Value = value


def _has_expression(obj, prop):
    return any(path == prop or path == "." + prop
               for path, _ in getattr(obj, "ExpressionEngine", []) or [])


def _box_side(obj, local_face):
    """(property, outward local axis) for a face of a Part::Box."""
    if not isinstance(local_face.Surface, Part.Plane):
        return None
    n = local_face.normalAt(0, 0)
    c = local_face.CenterOfMass
    size = {"x": obj.Length.Value, "y": obj.Width.Value, "z": obj.Height.Value}
    for axis, prop, unit in (("x", "Length", FreeCAD.Vector(1, 0, 0)),
                             ("y", "Width", FreeCAD.Vector(0, 1, 0)),
                             ("z", "Height", FreeCAD.Vector(0, 0, 1))):
        if abs(n.dot(unit)) >= AXIS_DOT:
            sign = 1 if getattr(c, axis) > size[axis] / 2 else -1
            return prop, unit * sign
    return None


def _cylinder_side(obj, local_face):
    """(property, outward local axis or None for the radius) for a face of a
    Part::Cylinder."""
    z = FreeCAD.Vector(0, 0, 1)
    if isinstance(local_face.Surface, Part.Plane):
        if abs(local_face.normalAt(0, 0).dot(z)) < AXIS_DOT:
            return None    # the cut face of a cylinder with Angle < 360
        sign = 1 if local_face.CenterOfMass.z > obj.Height.Value / 2 else -1
        return "Height", z * sign
    if isinstance(local_face.Surface, Part.Cylinder):
        return "Radius", None
    return None


def edit_for(obj, gface):
    """A PrimitiveEdit for pushing gface (in global coordinates) of obj, or
    None if obj isn't a plain primitive or the face doesn't map onto one of
    its dimensions."""
    if obj is None or obj.TypeId not in ("Part::Box", "Part::Cylinder"):
        return None
    parent = obj.getParentGeoFeatureGroup()
    if parent is not None and parent.TypeId == "PartDesign::Body":
        return None
    gp = obj.getGlobalPlacement()
    local_face = gface.transformed(gp.inverse().toMatrix())
    side = (_box_side if obj.TypeId == "Part::Box" else _cylinder_side)(obj, local_face)
    if side is None:
        return None
    prop, axis = side
    if _has_expression(obj, prop) or (_negative(axis) and _has_expression(obj, "Placement")):
        # A bound dimension would be overwritten on the next recompute.
        return None
    return PrimitiveEdit(obj, prop, axis, gface)


class PrimitiveEdit:
    def __init__(self, obj, prop, axis, gface):
        self.target = obj
        self.Document = obj.Document
        self.prop = prop
        self.axis = axis                 # outward local axis; None: radius
        self.start_size = getattr(obj, prop).Value
        self.start_base = FreeCAD.Vector(obj.Placement.Base)
        gp = obj.getGlobalPlacement()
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
        size = self.start_size + d
        if size < MIN_SIZE:
            self.error = (f"That would make the {self.prop} "
                          f"{size:.2f} mm: it must stay above 0.")
            return
        self.error = ""
        obj = self.target
        setattr(obj, self.prop, size)
        if _negative(self.axis):
            # The bottom or a -X / -Y side: the box's origin moves with it,
            # so the opposite face stays where it was.
            shift = obj.Placement.Rotation.multVec(self.axis * d)
            pl = obj.Placement
            pl.Base = self.start_base + shift
            obj.Placement = pl

    def edit_error(self):
        return self.error

    def distance_function(self):
        """(f, kind) as upto.distance_function gives for a feature: f maps a
        global point to the distance that puts the face through it."""
        gp = self.global_placement
        if self.axis is None:
            centre = gp.Base
            direction = gp.Rotation.multVec(FreeCAD.Vector(0, 0, 1))
            r0 = self.start_size

            def f(q):
                v = q - centre
                radial = v - direction * v.dot(direction)
                return radial.Length - r0
            return f, "Cylinder"
        n = gp.Rotation.multVec(self.axis)
        p0 = self.gface.Vertexes[0].Point
        return (lambda q: (q - p0).dot(n)), "Plane"
