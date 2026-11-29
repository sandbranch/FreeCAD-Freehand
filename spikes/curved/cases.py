"""Shared test solids and analytic expectations for the curved-face
push-pull spikes and tests (CLAUDE.md Spike 6). Each case returns
(solid, target_face)."""
import math

import FreeCAD as App
import Part

V = App.Vector
PI = math.pi


# ---------------------------------------------------------------- solids
def cyl_boss():
    s = Part.makeCylinder(5, 10)
    return s, _face_of(s, Part.Cylinder)


def through_hole():
    s = Part.makeBox(30, 30, 10).cut(Part.makeCylinder(5, 10, V(15, 15, 0)))
    return s, _face_of(s, Part.Cylinder)


def blind_hole():
    s = Part.makeBox(30, 30, 10).cut(Part.makeCylinder(5, 6, V(15, 15, 4)))
    return s, _face_of(s, Part.Cylinder)


def boss_on_plate():
    s = Part.makeBox(30, 30, 5).fuse(Part.makeCylinder(5, 10, V(15, 15, 5))).removeSplitter()
    s = s.Solids[0]
    return s, _face_of(s, Part.Cylinder)


def cone():
    s = Part.makeCone(5, 2, 10)
    return s, _face_of(s, Part.Cone)


def countersink():
    # 90 degree countersink: cone from r=8 at the top (z=10) to r=3 at z=5,
    # then a through hole r=3.
    tool = Part.makeCone(3, 8, 5, V(15, 15, 5)).fuse(Part.makeCylinder(3, 10, V(15, 15, 0)))
    s = Part.makeBox(30, 30, 10).cut(tool)
    return s, _face_of(s, Part.Cone)


def sphere():
    s = Part.makeSphere(5)
    return s, s.Faces[0]


def hemisphere():
    s = Part.makeSphere(5, V(0, 0, 0), V(0, 0, 1), 0, 90)
    return s, _face_of(s, Part.Sphere)


def sphere_cap():
    # sphere r=5 cut by z >= 2: spherical cap of height 3
    s = Part.makeSphere(5).common(Part.makeBox(20, 20, 10, V(-10, -10, 2)))
    s = s.Solids[0]
    return s, _face_of(s, Part.Sphere)


def torus():
    s = Part.makeTorus(10, 3)
    return s, s.Faces[0]


def box_fillet():
    b = Part.makeBox(20, 20, 20)
    e = [e for e in b.Edges if abs(e.CenterOfMass.x - 20) < 1e-9 and abs(e.CenterOfMass.z - 20) < 1e-9][0]
    s = b.makeFillet(3, [e])
    return s, _face_of(s, Part.Cylinder)


def cyl_top_fillet():
    c = Part.makeCylinder(5, 10)
    e = [e for e in c.Edges if abs(e.CenterOfMass.z - 10) < 1e-9 and e.Curve.__class__ is Part.Circle][0]
    s = c.makeFillet(1, [e])
    return s, _face_of(s, Part.Toroid)


def bspline_loft():
    # loft circle r=5 (z=0) to ellipse 6x3 (z=10): B-spline side face
    c = Part.Wire(Part.makeCircle(5))
    el = Part.Ellipse(V(0, 0, 10), 6, 3).toShape()
    s = Part.makeLoft([c, Part.Wire(el)], True, False)
    return s, _face_of(s, Part.BSplineSurface)


def bspline_wavy_wall():
    # box-like solid whose +Y wall is a B-spline extrusion surface
    pts = [V(0, 20, 0), V(5, 22, 0), V(10, 19, 0), V(15, 21, 0), V(20, 20, 0)]
    bs = Part.BSplineCurve()
    bs.interpolate(pts)
    w = Part.Wire([Part.LineSegment(V(0, 0, 0), V(20, 0, 0)).toShape(),
                   Part.LineSegment(V(20, 0, 0), V(20, 20, 0)).toShape(),
                   bs.toShape().reversed() if False else Part.Edge(bs).reversed(),
                   Part.LineSegment(V(0, 20, 0), V(0, 0, 0)).toShape()])
    s = Part.Face(w).extrude(V(0, 0, 10))
    f = [f for f in s.Faces if not isinstance(f.Surface, Part.Plane)][0]
    return s, f


def _face_of(shape, cls):
    fs = [f for f in shape.Faces if isinstance(f.Surface, cls)]
    if not fs:
        raise RuntimeError(f"no {cls.__name__} face in {[type(f.Surface).__name__ for f in shape.Faces]}")
    return fs[0]


# ------------------------------------------------- analytic expectations
def frustum(r1, r2, h):
    return PI * h / 3 * (r1 * r1 + r1 * r2 + r2 * r2)


def cap(R, h):
    return PI * h * h * (3 * R - h) / 3


ALPHA_CONE = math.atan(3 / 10)          # cone half angle (r 5 -> 2 over h 10)
ALPHA_CSK = math.radians(45)


def expected(case, d):
    """Volume after offsetting the target face by d along its outward
    normal with the neighbouring faces extended / trimmed to meet it (the
    'neighbours adjusted' meaning of push-pull). None = not analytic."""
    if case == "cyl_boss":
        return PI * (5 + d) ** 2 * 10
    if case == "through_hole":
        return 9000 - PI * (5 - d) ** 2 * 10
    if case == "blind_hole":
        return 9000 - PI * (5 - d) ** 2 * 6
    if case == "boss_on_plate":
        return 4500 + PI * (5 + d) ** 2 * 10
    if case == "cone":
        k = d / math.cos(ALPHA_CONE)
        return frustum(5 + k, 2 + k, 10)
    if case == "countersink":
        # The cone's radius shrinks by k at every z, so it now meets the
        # unchanged r=3 hole wall at z = 5 + k (45 degree cone), not z = 5.
        k = d / math.cos(ALPHA_CSK)
        return 9000 - frustum(3, 8 - k, 5 - k) - PI * 9 * (5 + k)
    if case == "sphere":
        return 4 / 3 * PI * (5 + d) ** 3
    if case == "hemisphere":
        return 2 / 3 * PI * (5 + d) ** 3
    if case == "sphere_cap":
        R = 5 + d
        return cap(R, R - 2)
    if case == "torus":
        return 2 * PI * PI * 10 * (3 + d) ** 2
    return None


CASES = [
    ("cyl_boss", cyl_boss), ("through_hole", through_hole), ("blind_hole", blind_hole),
    ("boss_on_plate", boss_on_plate), ("cone", cone), ("countersink", countersink),
    ("sphere", sphere), ("hemisphere", hemisphere), ("sphere_cap", sphere_cap),
    ("torus", torus), ("box_fillet", box_fillet), ("cyl_top_fillet", cyl_top_fillet),
    ("bspline_loft", bspline_loft), ("bspline_wavy_wall", bspline_wavy_wall),
]
