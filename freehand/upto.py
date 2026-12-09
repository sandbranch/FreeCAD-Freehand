"""Up to: the push/pull distance that makes a face pass through a point,
an edge or a face. Shared by the task panel's Up to picks and the drag
tool's snapping.

Each target face gives a function from a point to the distance that puts
the face through that point (CLAUDE.md "Up to for round faces"): flat,
(p - p0) . n; round, the signed radial offset, negated for a concave face.
A picked shape is accepted when all its sample points give the same
distance, so a flat target takes a vertex or anything parallel, a round
target a vertex or anything coaxial.
"""

import FreeCAD
import Part

from freehand.curved import _domain_samples, distance_to_point_function
from freehand.feature import _base_and_target
from freehand.placement import global_placement

# A picked edge or face gives one distance when all its sample points agree
# to within this (mm).
FLAT_TOL = 1e-6


def distance_function(obj, root=None, sub=None):
    """(f, kind): f maps a point in global coordinates to the distance that
    puts obj's target face through it; kind is the target surface type.
    None if the target face can no longer be found. obj may also be a
    primitive edit (freehand/primitive.py), which knows its own.

    root and sub: a click's top-level object and sub-path, so a feature
    seen through a Link is measured where that copy is; else the click
    the feature was made with (Proxy.click), else its Body's own place."""
    if hasattr(obj, "distance_function"):
        return obj.distance_function()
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
    if root is None:
        root, sub = getattr(getattr(obj, "Proxy", None), "click", (None, None))
        if root is not None and getattr(root, "Document", None) is None:
            root, sub = None, None      # the clicked object was deleted
    if root is not None and body is not None:
        try:
            frame = global_placement(body, root, sub)
        except Exception:
            frame = global_placement(body)
        return _in_frame(local, frame.inverse()), kind
    to_local = global_placement(body).inverse() if body is not None \
        else FreeCAD.Placement()
    return (lambda q: local(to_local.multVec(q))), kind


def _in_frame(local, to_local):
    return lambda q: local(to_local.multVec(q))


def sample_points(shape):
    """Points that must all give one distance for shape to be a flush
    target, or None for an unsupported shape type."""
    if isinstance(shape, Part.Vertex):
        return [shape.Point]
    if isinstance(shape, Part.Edge):
        return shape.discretize(16)
    if isinstance(shape, Part.Face):
        # Tessellation alone is not enough: a flat disc tessellates to rim
        # points only, which made a disc look coaxial. Add interior points
        # from the face's own parameter domain.
        size = max(shape.BoundBox.DiagonalLength / 40, 1e-3)
        points = list(shape.tessellate(size)[0]) + [v.Point for v in shape.Vertexes]
        return points + [q for q, _ in _domain_samples(shape)]
    return None


def distance_to(found, shape):
    """Distance that makes the target face pass through shape (a Vertex,
    Edge or Face in global coordinates), given found = distance_function().
    Returns (distance, None), or (None, reason)."""
    if found is None:
        return None, "The face being moved can no longer be found."
    f, kind = found
    points = sample_points(shape)
    if points is None:
        return None, "Pick a vertex, an edge or a face."
    values = [f(q) for q in points]
    if max(values) - min(values) > FLAT_TOL:
        what = "edge" if isinstance(shape, Part.Edge) else "face"
        if kind == "Plane":
            return None, (f"That {what} is not parallel to the face being moved. "
                          "Pick a vertex, or a parallel edge or face.")
        return None, (f"That {what} is not coaxial with the round face being moved. "
                      "Pick a vertex, or a coaxial edge or face.")
    return values[0], None
