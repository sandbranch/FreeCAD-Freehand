"""Headless test: a push/pull that edits a primitive (freehand/primitive.py)
gives exactly the solid the Body path (PushPullFeature) gives for the same
face and distance. The Body path's geometry is verified against analytic
volumes in test_feature_headless.py and test_curved_headless.py, so this
checks the per-primitive formulas (cone slopes, pointed tips, shifts of the
origin) against it rather than against hand-derived numbers.

Run: freecadcmd spikes/test_primitive_headless.py
Prints "All assertions passed." only if every check ran clean.
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import FreeCAD as App  # noqa: E402
import Part  # noqa: E402

from freehand.feature import make_push_pull  # noqa: E402
from freehand.primitive import edit_for  # noqa: E402
from freehand.placement import global_placement  # noqa: E402

V = App.Vector
doc = App.newDocument("PrimitiveHeadless")
PLACE = App.Placement(V(7, -4, 2), App.Rotation(V(1, 2, 3), 37))


def make(kind, **props):
    obj = doc.addObject(kind, kind.split("::")[1])
    for k, v in props.items():
        setattr(obj, k, v)
    obj.Placement = PLACE
    doc.recompute()
    return obj


def via_body(obj, face_index, d):
    """The Body path's result for the same push, in global coordinates."""
    loose = doc.addObject("Part::Feature", "Loose")
    loose.Shape = obj.Shape.copy()
    doc.recompute()
    pp = make_push_pull(doc, loose, loose.Shape.Faces[face_index], d)
    doc.recompute()
    s = pp.Shape.copy()
    s.Placement = global_placement(pp.getParentGeoFeatureGroup()).multiply(s.Placement)
    ok = pp.Shape.isValid() and "Invalid" not in pp.State and len(pp.Shape.Solids) == 1
    names = [o.Name for o in doc.Objects
             if o.Name.startswith(("Body", "PushPull", "BaseFeature", "Loose", "Origin"))
             or o.TypeId in ("App::Line", "App::Plane", "App::Point")]
    for n in names:
        if doc.getObject(n) is not None:
            doc.removeObject(n)
    return s if ok else None


def via_primitive(obj, face_index, d):
    gface = obj.Shape.Faces[face_index]
    edit = edit_for(obj, gface)
    if edit is None:
        return None, "not a primitive edit"
    saved = {p: obj.getPropertyByName(p) for p in obj.PropertiesList
             if p in ("Length", "Width", "Height", "Radius", "Radius1", "Radius2", "Placement")}
    edit.Distance = d
    doc.recompute()
    s = obj.Shape.copy() if not edit.edit_error() else None
    err = edit.edit_error()
    for p, v in saved.items():
        setattr(obj, p, v)
    doc.recompute()
    return s, err


checked = 0
cases = [
    ("Part::Box", dict(Length=10, Width=6, Height=4), (3.0, -1.5)),
    ("Part::Cylinder", dict(Radius=4, Height=10), (2.0, -1.0)),
    ("Part::Cone", dict(Radius1=5, Radius2=2, Height=10), (1.0, -1.0)),
    ("Part::Cone", dict(Radius1=2, Radius2=5, Height=10), (1.0, -1.0)),
    ("Part::Cone", dict(Radius1=5, Radius2=0, Height=10), (1.0, -1.0)),
    ("Part::Cone", dict(Radius1=0, Radius2=4, Height=8), (1.0, -1.0)),
    ("Part::Sphere", dict(Radius=5), (2.0, -2.0)),
    ("Part::Torus", dict(Radius1=10, Radius2=2), (1.0, -1.0)),
]
for kind, props, distances in cases:
    obj = make(kind, **props)
    for i, face in enumerate(obj.Shape.Faces):
        for d in distances:
            want = via_body(obj, i, d)
            got, err = via_primitive(obj, i, d)
            label = f"{kind} {props} Face{i + 1} ({type(face.Surface).__name__}) d={d:+}"
            # A cone's flat ends take the Body path (freehand/primitive.py);
            # every other face of these primitives is edited in place.
            cone_end = kind == "Part::Cone" and isinstance(face.Surface, Part.Plane)
            assert (err == "not a primitive edit") == cone_end, f"{label}: {err}"
            if cone_end:
                print(label, "Body path, as intended")
                continue
            if want is None:
                print(label, "Body path refuses; primitive:", err or "accepted")
                continue
            assert got is not None, f"{label}: refused ({err}) but the Body path gives a solid"
            diff = got.cut(want).Volume + want.cut(got).Volume
            print(f"{label}: volume {got.Volume:.6f} vs {want.Volume:.6f}, difference {diff:.2e}")
            assert abs(got.Volume - want.Volume) < 1e-6 * max(1, want.Volume), label
            assert diff < 1e-6 * max(1, want.Volume), label
            checked += 1
    doc.removeObject(obj.Name)

# Refusals with a reason instead of a broken primitive.
box = make("Part::Box", Length=10, Width=10, Height=4)
top = [f for f in box.Shape.Faces if PLACE.Rotation.inverted().multVec(f.normalAt(0, 0)).z > 0.99][0]
e = edit_for(box, top)
e.Distance = -4
assert e.edit_error() and box.Height.Value == 4, e.edit_error()
tor = make("Part::Torus", Radius1=5, Radius2=2)
e = edit_for(tor, tor.Shape.Faces[0])
e.Distance = 3
assert "close up" in e.edit_error() and tor.Radius2.Value == 2
# Partial sphere and torus, bound dimensions: not primitive edits.
half = make("Part::Sphere", Radius=5, Angle1=0)
assert all(edit_for(half, f) is None for f in half.Shape.Faces)
bound = make("Part::Box", Length=10, Width=10, Height=4)
bound.setExpression("Height", "Box.Length")
doc.recompute()
btop = [f for f in bound.Shape.Faces
        if PLACE.Rotation.inverted().multVec(f.normalAt(0, 0)).z > 0.99][0]
assert edit_for(bound, btop) is None
print("checked", checked, "pushes against the Body path")
assert checked >= 30
print("All assertions passed.")
