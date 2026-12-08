"""Curved-face push-pull (CLAUDE.md Spike 6).

Planar faces go through BRepFeat_MakePrism (feature.py). Curved faces are a
different operation (Spike 3): the face is offset along its own normal, and
the neighbouring faces are extended or trimmed to meet the offset face, the
way changing a hole or boss radius in a sketch would.

The OCCT routes FreeCAD exposes for that were measured in
spikes/curved/spike_curved_approaches.py and none of them covers the common
cases on its own (makeThickness fails on holes and bosses on plates;
makeOffsetShape(fill=True) is wrong on cones and fails on spheres; sewing or
replaceShape never closes the solid). What this module does instead:

1. Build the solid "band" between the face's analytic surface and its offset
   (a tube, conical shell, spherical shell or toroidal shell), oversized
   along the surface so the neighbours do the trimming.
2. Intersect the band with the region bounded by each neighbouring face's
   extended surface, on the side the target face lies (half-space for a
   plane, inside/outside of a cylinder, cone or sphere).
3. Check the trimmed band still covers every sampled point of the face (so
   a neighbour whose extension cuts through the face is caught instead of
   silently producing a partial edit).
4. Fuse the band (push, d > 0) or cut it (pull, d < 0), refine, and require
   a single valid solid whose volume moved in the right direction.

Faces with a tangent neighbour (fillets, slot ends) are refused: once the
face is offset it no longer meets a tangent neighbour, so "keep the
neighbours, move the face" has no answer there. Change the fillet radius in
the Fillet feature instead.

Supported surfaces: Part.Cylinder, Part.Cone, Part.Sphere, Part.Toroid.
Supported neighbour surfaces: those four plus Part.Plane.
"""

import math

import FreeCAD
import Part

V = FreeCAD.Vector

SUPPORTED_SURFACES = (Part.Cylinder, Part.Cone, Part.Sphere, Part.Toroid)
_TANGENT_DOT = 0.999
_INSIDE_TOL = 1e-6


class CurvedPushPullError(ValueError):
    """Raised with a user-facing message when a curved push-pull can't be
    done. Subclass of ValueError so commands.py's existing handler shows it."""


def is_supported_curved(face):
    return isinstance(face.Surface, SUPPORTED_SURFACES)


# ------------------------------------------------------------ face sampling
def _domain_samples(face, n=7):
    """(point, outward_normal) pairs at interior uv points of the face."""
    u0, u1, v0, v1 = face.ParameterRange
    out = []
    for i in range(n):
        for j in range(n):
            u = u0 + (u1 - u0) * (i + 0.5) / n
            v = v0 + (v1 - v0) * (j + 0.5) / n
            if not face.isPartOfDomain(u, v):
                continue
            out.append((face.valueAt(u, v), face.normalAt(u, v)))
    if not out:
        raise CurvedPushPullError("Could not sample the selected face")
    return out


def _outward_sign(solid, face):
    """+1 if face.normalAt points out of solid, -1 if it points in.

    Decided by testing, not assumed from face orientation flags."""
    p, n = _domain_samples(face, 3)[0]
    eps = max(1e-3, solid.BoundBox.DiagonalLength * 1e-5)
    out_plus = not solid.isInside(p + n * eps, 0.0, False)
    out_minus = not solid.isInside(p - n * eps, 0.0, False)
    if out_plus and not out_minus:
        return 1.0
    if out_minus and not out_plus:
        return -1.0
    raise CurvedPushPullError("Could not tell which side of the face is material")


# ------------------------------------------------------- primitive regions
def _rotation_to(direction):
    return FreeCAD.Rotation(V(0, 0, 1), direction)


# Extents: the band reaches `size` from the part's centre; neighbour
# regions reach _REGION * size, and their complements are taken inside a
# box of half-width _COMPLEMENT * size, so no trimming region ever ends
# inside the band (an early version used equal extents and left a stray
# slab of band far above a countersink).
_REGION = 4
_COMPLEMENT = 8


def _half_space(point, normal, size):
    """Solid box of the half-space on the +normal side of the plane."""
    big = _REGION * size
    b = Part.makeBox(2 * big, 2 * big, big, V(-big, -big, 0))
    b.Placement = FreeCAD.Placement(point, _rotation_to(normal))
    return b


def _on_axis(origin, axis, near):
    """Point on the line (origin, axis) closest to `near`."""
    return origin + axis * (near - origin).dot(axis)


def _long_cylinder(origin, axis, radius, size, near):
    """Cylinder of length 2*size centred where its axis passes `near`."""
    c = _on_axis(origin, axis, near)
    return Part.makeCylinder(radius, 2 * size, c - axis * size, axis)


def _cone_axis(cone):
    """(apex, unit axis pointing from the apex into the cone, semi-angle>0)."""
    axis = V(cone.Axis).normalize()
    alpha = cone.SemiAngle
    if alpha < 0:
        axis = -axis
        alpha = -alpha
    return V(cone.Apex), axis, alpha


def _cone_solid(apex, axis, alpha, far_axial):
    """Solid cone from apex out to the plane at axial distance far_axial."""
    h = far_axial
    if h <= 0:
        raise CurvedPushPullError("Cone construction out of range")
    return Part.makeCone(0, h * math.tan(alpha), h, apex, axis)


def _complement(region, size, center):
    h = _COMPLEMENT * size
    box = Part.makeBox(2 * h, 2 * h, 2 * h, center - V(h, h, h))
    return box.cut(region)


def _surface_region(surface, size, center):
    """Solid region bounded by the (extended) surface, or None if this
    surface type can't be a neighbour. 'Inside' convention: the half-space
    on the +normal side for a plane, the enclosed volume otherwise."""
    if isinstance(surface, Part.Plane):
        n = V(surface.Axis).normalize()
        anchor = center - n * (center - V(surface.Position)).dot(n)
        return _half_space(anchor, n, size)
    if isinstance(surface, Part.Cylinder):
        return _long_cylinder(V(surface.Center), V(surface.Axis).normalize(), surface.Radius,
                              _REGION * size, center)
    if isinstance(surface, Part.Cone):
        apex, axis, alpha = _cone_axis(surface)
        far = (center - apex).dot(axis) + _REGION * size
        return _cone_solid(apex, axis, alpha, far)
    if isinstance(surface, Part.Sphere):
        return Part.makeSphere(surface.Radius, V(surface.Center))
    return None


# -------------------------------------------------------------- the band
def _band(face, convex, d, size, center):
    """Solid between the face's full surface and its offset by d along the
    outward normal. `convex` = outward normal points away from the surface's
    centre / axis (a boss), False for a hole or cavity."""
    s = face.Surface
    grow = d if convex else -d   # change of radius-like parameter
    if isinstance(s, Part.Cylinder):
        c, a, r = V(s.Center), V(s.Axis).normalize(), s.Radius
        r2 = r + grow
        if r2 <= 1e-6:
            raise CurvedPushPullError(f"Distance {d:g} would shrink the radius {r:g} to nothing")
        hi, lo = max(r, r2), min(r, r2)
        return _long_cylinder(c, a, hi, size, center).cut(_long_cylinder(c, a, lo, size, center))
    if isinstance(s, Part.Sphere):
        c, r = V(s.Center), s.Radius
        r2 = r + grow
        if r2 <= 1e-6:
            raise CurvedPushPullError(f"Distance {d:g} would shrink the radius {r:g} to nothing")
        return Part.makeSphere(max(r, r2), c).cut(Part.makeSphere(min(r, r2), c))
    if isinstance(s, Part.Toroid):
        c, a = V(s.Center), V(s.Axis).normalize()
        R, r = s.MajorRadius, s.MinorRadius
        r2 = r + grow
        if r2 <= 1e-6:
            raise CurvedPushPullError(f"Distance {d:g} would shrink the tube radius {r:g} to nothing")
        if r2 >= R:
            raise CurvedPushPullError(f"Distance {d:g} would make the torus self-intersect (tube radius >= {R:g})")
        return Part.makeTorus(R, max(r, r2), c, a).cut(Part.makeTorus(R, min(r, r2), c, a))
    if isinstance(s, Part.Cone):
        apex, axis, alpha = _cone_axis(s)
        # Offsetting a cone by `grow` along its outward normal gives the same
        # cone with the apex moved by -grow/sin(alpha) along the axis.
        apex2 = apex - axis * (grow / math.sin(alpha))
        far = (center - apex).dot(axis) + size + abs(grow) / math.sin(alpha)
        k1 = _cone_solid(apex, axis, alpha, far)
        k2 = _cone_solid(apex2, axis, alpha, far - (apex2 - apex).dot(axis))
        return k2.cut(k1) if grow > 0 else k1.cut(k2)
    raise CurvedPushPullError(f"Unsupported surface {type(s).__name__}")


def _is_convex(face, p, n_out):
    s = face.Surface
    if isinstance(s, Part.Sphere):
        radial = p - V(s.Center)
    elif isinstance(s, Part.Toroid):
        c, a = V(s.Center), V(s.Axis).normalize()
        w = p - c
        w = w - a * w.dot(a)
        q = c + V(w).normalize() * s.MajorRadius
        radial = p - q
    else:  # Cylinder, Cone
        if isinstance(s, Part.Cone):
            c, a, _ = _cone_axis(s)
        else:
            c, a = V(s.Center), V(s.Axis).normalize()
        w = p - c
        radial = w - a * w.dot(a)
    return n_out.dot(radial) > 0


def _radial_offset(surface, p):
    """Signed normal distance from the surface to point p, positive away
    from the axis / centre / tube centre: the change of the radius-like
    parameter that `_band`'s `grow` must make for the offset surface to
    pass through p. For a cone, offsetting by grow moves the apex by
    -grow/sin(alpha) (see _band), so grow = rho cos(alpha) - h sin(alpha)."""
    if isinstance(surface, Part.Sphere):
        return (p - V(surface.Center)).Length - surface.Radius
    if isinstance(surface, Part.Toroid):
        c, a = V(surface.Center), V(surface.Axis).normalize()
        w = p - c
        h = w.dot(a)
        rho = (w - a * h).Length
        return math.hypot(rho - surface.MajorRadius, h) - surface.MinorRadius
    if isinstance(surface, Part.Cone):
        apex, a, alpha = _cone_axis(surface)
        w = p - apex
        h = w.dot(a)
        rho = (w - a * h).Length
        return rho * math.cos(alpha) - h * math.sin(alpha)
    if isinstance(surface, Part.Cylinder):
        c, a = V(surface.Center), V(surface.Axis).normalize()
        w = p - c
        return (w - a * w.dot(a)).Length - surface.Radius
    raise CurvedPushPullError(f"Unsupported surface {type(surface).__name__}")


def distance_to_point_function(solid, face):
    """A function p -> the push/pull distance that makes `face` (of `solid`,
    same frame as p) pass through p, with push/pull's sign: positive adds
    material. Used by the task panel's Up to."""
    sign = _outward_sign(solid, face)
    p0, n0 = _domain_samples(face)[0]
    convex = _is_convex(face, p0, n0 * sign)
    surface = face.Surface
    k = 1.0 if convex else -1.0
    return lambda p: k * _radial_offset(surface, V(p))


# ------------------------------------------------------------- neighbours
def _neighbours(solid, face):
    """[(neighbour_face, shared_edges)] for faces sharing an edge with face."""
    own = face.Edges
    result = []
    for f in solid.Faces:
        if f.isSame(face):
            continue
        shared = [e for e in f.Edges if any(e.isSame(o) for o in own)]
        if shared:
            result.append((f, shared))
    return result


def _normal_at_point(face, p):
    u, v = face.Surface.parameter(p)
    return face.normalAt(u, v)


def _check_not_tangent(face, nb, edges):
    for e in edges:
        p = e.valueAt(0.5 * (e.FirstParameter + e.LastParameter))
        if abs(_normal_at_point(face, p).dot(_normal_at_point(nb, p))) > _TANGENT_DOT:
            raise CurvedPushPullError(
                "The selected face meets a neighbouring face tangentially (a fillet or "
                "a slot end). Offsetting it would leave the neighbour unreachable; change "
                "the radius in the feature that made it instead."
            )


# ---------------------------------------------------------------- driver
def offset_band(solid, face, distance):
    """The solid region between `face` and its offset by `distance`, closed
    by the extended neighbouring faces: fuse it with `solid` for a push,
    cut it for a pull."""
    if distance == 0:
        raise CurvedPushPullError("Push/pull distance cannot be zero")
    if not is_supported_curved(face):
        raise CurvedPushPullError(
            f"Curved push/pull supports cylinders, cones, spheres and tori, not "
            f"{type(face.Surface).__name__}"
        )

    sign = _outward_sign(solid, face)
    samples = [(p, n * sign) for p, n in _domain_samples(face)]
    p0, n0 = samples[len(samples) // 2]
    convex = _is_convex(face, p0, n0)

    size = solid.BoundBox.DiagonalLength + abs(distance) * 2
    center = solid.BoundBox.Center
    band = _band(face, convex, distance, size, center)

    for nb, edges in _neighbours(solid, face):
        _check_not_tangent(face, nb, edges)
        region = _surface_region(nb.Surface, size, center)
        if region is None:
            raise CurvedPushPullError(
                f"A neighbouring face is a {type(nb.Surface).__name__}; curved push/pull "
                f"can only extend planes, cylinders, cones and spheres"
            )
        # The side of the neighbour's surface the target face lies on: judge
        # it at the sample point farthest from the shared edges, where the
        # answer is least ambiguous.
        far_p = max(samples, key=lambda s: min(e.distToShape(Part.Vertex(s[0]))[0] for e in edges))[0]
        if not region.isInside(far_p, _INSIDE_TOL, True):
            region = _complement(region, size, center)
        band = band.common(region)

    # Step only a little way off the face: a long step (half the distance)
    # leaves the band near an oblique neighbour on large distances and
    # falsely refused a valid 2.9 mm pull of a spherical cap.
    probe = min(abs(distance) * 0.5, 1e-2 * math.sqrt(face.Area))
    direction = 1.0 if distance > 0 else -1.0
    for p, n in samples:
        if not band.isInside(p + n * (direction * probe), _INSIDE_TOL, True):
            raise CurvedPushPullError(
                "A neighbouring face's extension cuts through the selected face; "
                "this shape is not supported by curved push/pull"
            )
    return band


def curved_push_pull(solid, face, distance):
    """Return a new solid with the curved `face` of `solid` offset by
    `distance` along its outward normal (positive adds material), the
    neighbouring faces extended or trimmed to meet it."""
    band = offset_band(solid, face, distance)
    result = solid.fuse(band) if distance > 0 else solid.cut(band)
    result = result.removeSplitter()
    if len(result.Solids) != 1:
        raise CurvedPushPullError(
            f"Push/pull produced {len(result.Solids)} solids instead of one; try a smaller distance"
        )
    result = result.Solids[0]
    if not result.isValid():
        raise CurvedPushPullError("Push/pull produced an invalid solid")
    dv = result.Volume - solid.Volume
    if dv * distance <= 0:
        raise CurvedPushPullError("Push/pull did not change the volume in the expected direction")
    return result
