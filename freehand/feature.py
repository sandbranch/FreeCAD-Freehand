"""Parametric push-pull feature.

Planar faces go through Part.BRepFeat.MakePrism (validated in
spikes/spike_prism.py, spikes/spike_prism_scaling.py,
spikes/spike_prism_failure.py; see CLAUDE.md Spikes 1-2). Cylindrical,
conical, spherical and toroidal faces go through freehand/curved.py, a
separate pipeline (offset the face, extend the neighbours; see CLAUDE.md
Spikes 3 and 6). The same feature handles both and picks the path from the
target face's surface type.

PushPullFeature is a PartDesign::FeaturePython wrapped into a real
PartDesign::Body/Tip (see CLAUDE.md Spike 4), so its output is a normal
PartDesign object like Pad/Pocket - not a parallel representation.
"""

import FreeCAD
import Part

from freehand.curved import curved_push_pull, is_supported_curved
from freehand.placement import global_placement


# View properties that make up how a solid looks. Not DiffuseColor (one
# colour per face): a push/pull changes the faces, so per-face colours
# would no longer line up.
_LOOK = ("ShapeAppearance", "Transparency", "LineColor", "PointColor")


def copy_look(src, dst):
    """Give dst the appearance of src (both document objects), so a solid
    keeps its colour when it is wrapped into a Body and when it is pushed
    or pulled. A new Body, its base feature and every new feature otherwise
    start in FreeCAD's default grey (David saw coloured boxes turn grey on
    their first push/pull). GUI only; does nothing headless."""
    if not FreeCAD.GuiUp or src is None or dst is None:
        return
    s, d = getattr(src, "ViewObject", None), getattr(dst, "ViewObject", None)
    if s is None or d is None:
        return
    for prop in _LOOK:
        if hasattr(s, prop) and hasattr(d, prop):
            try:
                setattr(d, prop, getattr(s, prop))
            except Exception:
                pass
    if not hasattr(s, "ShapeAppearance") and hasattr(s, "ShapeColor") and hasattr(d, "ShapeColor"):
        d.ShapeColor = s.ShapeColor


def _body_and_base_object(base_feature):
    """Return (body, base_object, to_local) to chain a new PushPull feature
    onto. to_local is the Placement that maps a face taken from
    base_feature.Shape into base_object.Shape's frame.

    If base_feature is already part of a PartDesign::Body, chain directly
    onto the body's current Tip - Body/Tip auto-visibility means the Tip is
    the only feature the user could have clicked a face on in the first
    place, so this is always what was actually selected.

    Otherwise base_feature is a loose solid outside any Body (e.g. a plain
    Part::Box never added to one) - wrap it via Body.BaseFeature and chain
    onto the resulting auto-created wrapper object, not the loose object
    directly. Chaining straight to the loose object still works but leaves
    it outside the Body's allowed scope and prints a recompute warning
    ("go out of the allowed scope") - see CLAUDE.md Spike 4.

    The wrapper (PartDesign::FeatureBase) copies base_feature's shape
    WITHOUT its Placement (measured: a Part::Box placed at (7,-4,2) and
    rotated came out at the origin, unrotated). So the new Body takes over
    base_feature's global placement, and faces selected on base_feature
    (which carry its Placement) are mapped back by to_local. Before this
    fix a placed loose solid either lost its face reference or jumped to
    the origin (CLAUDE.md Spike 6).
    """
    doc = base_feature.Document
    body = base_feature.getParentGeoFeatureGroup()
    if body is not None and body.TypeId == "PartDesign::Body":
        return body, body.Tip, FreeCAD.Placement()
    body = doc.addObject("PartDesign::Body", "Body")
    body.Placement = global_placement(base_feature)
    body.BaseFeature = base_feature
    doc.recompute()
    # base_feature itself is not a Body.Group member (it's referenced via
    # BaseFeature, not membership), so Body's auto-visibility never touches
    # it - its shape is now fully coincident with the wrapper's, so leaving
    # it visible would leave a redundant, independently-toggleable duplicate
    # in the tree. Hide it explicitly, matching native FreeCAD's own
    # "migrate to PartDesign body" behavior.
    if FreeCAD.GuiUp:
        base_feature.ViewObject.Visibility = False
    copy_look(base_feature, body)
    copy_look(base_feature, body.Tip)
    return body, body.Tip, base_feature.Placement.inverse()


def _surface_kind(face):
    """Name of the face's surface class, e.g. 'Plane', 'Cylinder'."""
    return type(face.Surface).__name__


def _surface_signature(face):
    """(axis, radius) of a curved face's surface, used to re-find it.

    axis is a unit vector (zero for a sphere, which has none); radius is
    the radius at the cone's reference circle, the minor radius for a torus.
    """
    s = face.Surface
    axis = FreeCAD.Vector(getattr(s, "Axis", FreeCAD.Vector(0, 0, 0)))
    if axis.Length > 0:
        axis.normalize()
    if isinstance(s, Part.Toroid):
        radius = s.MinorRadius
    else:
        radius = getattr(s, "Radius", 0.0)
    return axis, radius


def _matching_face(base_shape, centroid, normal, normal_tolerance=0.99,
                   kind="Plane", axis=None, radius=0.0):
    """Find the face in base_shape that geometrically matches a
    previously-recorded target, or None if nothing is close enough.

    Positional FaceIndex is not stable across recomputes (BRepFeat_MakePrism
    doesn't preserve face ordering - confirmed in test_feature_headless.py),
    and FreeCAD's TNP element-map API (setElementName) segfaults when called
    from a scripted FeaturePython, so this is deliberately just geometry,
    not the "real" topological naming system - see CLAUDE.md Spike 5's
    "Dead end" note before attempting that route again.

    Planar target (kind == "Plane"): only planes whose normal is within
    normal_tolerance of the recorded one are candidates (a side wall won't
    qualify), ranked by centroid distance. This also disambiguates two
    coplanar-but-disjoint face fragments by picking the closer one.

    Curved target: only faces of the same surface class whose axis is
    parallel to the recorded axis (either sense; spheres have none) are
    candidates, ranked by centroid distance plus radius difference, so an
    upstream radius edit is still followed but two concentric faces of
    different radius (a counterbore) are told apart.
    """
    best = None
    best_score = None
    for f in base_shape.Faces:
        if _surface_kind(f) != kind:
            continue
        if kind == "Plane":
            if f.normalAt(0, 0).dot(normal) < normal_tolerance:
                continue
            score = (f.CenterOfMass - centroid).Length
        else:
            f_axis, f_radius = _surface_signature(f)
            if axis is not None and axis.Length > 0 and abs(f_axis.dot(axis)) < normal_tolerance:
                continue
            score = (f.CenterOfMass - centroid).Length + abs(f_radius - radius)
        if best is None or score < best_score:
            best = f
            best_score = score
    return best


def _prism_push_pull(base_shape, face, distance):
    """Planar push-pull via BRepFeat_MakePrism (CLAUDE.md Spikes 1-2)."""
    fuse = 1 if distance > 0 else 0
    direction = face.normalAt(0, 0)
    if fuse == 0:
        direction = -direction

    mp = Part.BRepFeat.MakePrism()
    mp.init(base_shape, face, face, direction, fuse, True)
    mp.performUntilHeight(face, abs(distance))
    result = mp.shape()

    # isValid() alone is not sufficient - an out-of-range distance
    # cleanly returns an *empty* shape that still reports valid=True
    # (see CLAUDE.md Spike 2).
    if not result.Faces:
        raise ValueError(
            "This distance leaves no solid (a pull deeper than the part, or "
            "into an opposite face); try a smaller distance"
        )

    # BRepFeat_MakePrism doesn't merge the extended face back into the
    # coplanar face it grew from, leaving a cosmetic seam edge (and,
    # over a chain of push-pulls, a growing face count - see CLAUDE.md
    # Spike 1). removeSplitter() unifies same-domain faces; it returns
    # a Compound even for a single solid, so unwrap that case back to a
    # plain Solid to match what Part::Box/native features hand back.
    cleaned = result.removeSplitter()
    if len(cleaned.Solids) == 1:
        cleaned = cleaned.Solids[0]
    return cleaned


def _refined(shape):
    """removeSplitter(), unwrapped to a Solid when there is exactly one, so
    a curved face split into same-domain pieces (common in STEP imports)
    is offset as one face."""
    r = shape.removeSplitter()
    return r.Solids[0] if len(r.Solids) == 1 else r


def _add_target_properties(obj, face):
    """Record what is needed to re-find `face` on every recompute."""
    kind = _surface_kind(face)
    axis, radius = _surface_signature(face) if kind != "Plane" else (FreeCAD.Vector(), 0.0)
    obj.addProperty(
        "App::PropertyVector", "TargetCentroid", "PushPull",
        "Center of mass of the target face at creation time - used to "
        "re-locate it geometrically on recompute, since raw face "
        "position is not stable (see CLAUDE.md Spike 5)"
    ).TargetCentroid = face.CenterOfMass
    obj.addProperty(
        "App::PropertyVector", "TargetNormal", "PushPull",
        "Normal of the target face at creation time (planar faces)"
    ).TargetNormal = face.normalAt(0, 0)
    obj.addProperty(
        "App::PropertyString", "TargetSurface", "PushPull",
        "Surface type of the target face (Plane, Cylinder, Cone, Sphere, Toroid)"
    ).TargetSurface = kind
    obj.addProperty(
        "App::PropertyVector", "TargetAxis", "PushPull",
        "Axis of a curved target face's surface at creation time"
    ).TargetAxis = axis
    obj.addProperty(
        "App::PropertyFloat", "TargetRadius", "PushPull",
        "Radius of a curved target face's surface at creation time"
    ).TargetRadius = radius


def _check_face_supported(face):
    kind = _surface_kind(face)
    if kind != "Plane" and not is_supported_curved(face):
        raise ValueError(
            f"Push/pull supports planar, cylindrical, conical, spherical and "
            f"toroidal faces, not {kind} (B-spline faces: see CLAUDE.md Spike 6)"
        )


def _base_and_target(obj):
    """(base shape, target face) for a PushPull object, the face re-found
    geometrically on the current BaseFeature shape (None if it is gone),
    both in the Body's local coordinates. Also used by the task panel."""
    base_shape = obj.BaseFeature.Shape
    # Documents saved before curved support have no TargetSurface; they
    # were planar-only by construction.
    kind = getattr(obj, "TargetSurface", "") or "Plane"
    if kind != "Plane":
        base_shape = _refined(base_shape)
    face = _matching_face(
        base_shape, obj.TargetCentroid, obj.TargetNormal, kind=kind,
        axis=getattr(obj, "TargetAxis", None), radius=getattr(obj, "TargetRadius", 0.0),
    )
    return base_shape, face


class PushPullFeature:
    """Proxy for a PartDesign::FeaturePython object that push-pulls one
    face of a BaseFeature shape: planar faces by a prism, curved faces by
    offsetting them (see freehand/curved.py)."""

    def __init__(self, obj, base_feature, face, distance):
        _check_face_supported(face)
        # BaseFeature is intrinsic to PartDesign::FeaturePython, not a
        # property we add ourselves (see CLAUDE.md Spike 4).
        obj.BaseFeature = base_feature
        _add_target_properties(obj, face)
        obj.addProperty(
            "App::PropertyDistance", "Distance", "PushPull",
            "Positive pushes (adds material), negative pulls (removes material)"
        ).Distance = distance
        obj.Proxy = self

    def execute(self, obj):
        distance = obj.Distance.Value
        base_shape, face = _base_and_target(obj)
        if distance == 0 and base_shape is not None:
            # 0 changes nothing: pass the shape through. A drag that
            # continues this feature can pass through 0 on its way (see
            # freehand/tool.py); the task panel still refuses to create or
            # keep a 0 feature, as one that does nothing.
            obj.Shape = base_shape.copy()
            return
        kind = getattr(obj, "TargetSurface", "") or "Plane"
        if face is None:
            raise ValueError(
                "The target face could no longer be found on BaseFeature - "
                "it may have changed or been removed by an upstream edit"
            )

        if kind == "Plane":
            obj.Shape = _prism_push_pull(base_shape, face, distance)
        else:
            obj.Shape = curved_push_pull(base_shape, face, distance)

    def onChanged(self, obj, prop):
        pass


class ViewProviderPushPullFeature:
    def __init__(self, vobj):
        vobj.Proxy = self

    def attach(self, vobj):
        self.Object = vobj.Object

    # Editing: the Push/Pull task panel (freehand/taskpanel.py). Set
    # is_new before setEdit when the feature was just created, so Cancel
    # removes it instead of only restoring a distance.
    is_new = False

    def setEdit(self, vobj, mode=0):
        if mode != 0:
            return None  # let FreeCAD handle other modes (e.g. Transform)
        import FreeCADGui
        from freehand.taskpanel import PushPullTaskPanel
        is_new, self.is_new = self.is_new, False
        FreeCADGui.Control.showDialog(PushPullTaskPanel(vobj.Object, is_new))
        return True

    def unsetEdit(self, vobj, mode=0):
        if mode != 0:
            return None
        import FreeCADGui
        FreeCADGui.Control.closeDialog()
        return True

    def doubleClicked(self, vobj):
        import FreeCADGui
        if FreeCADGui.Control.activeDialog():
            return False
        FreeCADGui.ActiveDocument.setEdit(vobj.Object, 0)
        return True

    def getIcon(self):
        import os
        return os.path.join(os.path.dirname(os.path.dirname(__file__)),
                             "Resources", "icons", "PushPull.svg")

    def __getstate__(self):
        return None

    def __setstate__(self, state):
        return None


def make_push_pull(doc, base_feature, face, distance):
    """Create a new PushPull feature object in doc, wrapping base_feature
    into a PartDesign::Body first if it isn't already in one.

    face is the actual Part.Face the user selected (e.g. sel.SubObjects[0]
    from a GUI selection) - its geometry (not a positional index) is what
    gets recorded, after mapping it into base_object's frame (the Body
    wrapper drops base_feature's Placement; see _body_and_base_object).

    Uses body.newObject() rather than doc.addObject() + manually mutating
    body.Group/body.Tip - the latter creates a working feature (correct
    Shape/BaseFeature chain) but silently skips Body's own C++ bookkeeping
    that drives auto-visibility (hiding the previous Tip, showing the new
    one). newObject() triggers that bookkeeping and also auto-sets
    BaseFeature to the current Tip - see CLAUDE.md Spike 4.
    """
    # Refuse before touching the document, so a refusal leaves no orphan
    # feature or wrapper Body behind.
    _check_face_supported(face)
    body, base_object, to_local = _body_and_base_object(base_feature)
    if not to_local.isIdentity():
        face = face.transformed(to_local.toMatrix())
    obj = body.newObject("PartDesign::FeaturePython", "PushPull")
    PushPullFeature(obj, base_object, face, distance)
    if FreeCAD.GuiUp:
        ViewProviderPushPullFeature(obj.ViewObject)
        copy_look(base_object, obj)
    return obj


def push_pull_clicked(doc, base, face, distance, gface=None, top=None, sub=None):
    """make_push_pull for a face as clicked: base and face as the resolved
    selection gives them, gface the face in global coordinates, top and sub
    the click's top-level object and sub-path.

    A click on a Link selects the Link itself. Freehand then pushes what
    the Link points to, so every copy follows (as Links do, and as
    SketchUp's components do): a linked Body gets the new feature; any
    other linked solid is wrapped into a Body as usual, and every Link
    that pointed at it is pointed at that Body. Measured before this
    (CLAUDE.md "Links"): the Link itself was wrapped into a new Body and
    hidden, so the clicked copy became independent, the original and the
    other copies stayed as they were, and the new Body depended on a
    hidden Link. The click path is kept on the feature (Proxy.click, for
    this session) so Up to and snapping measure from the clicked copy."""
    linked = _linked(base)
    if linked is not None:
        refuse_other_document(linked, top or base)
    if linked is None or gface is None:
        obj = make_push_pull(doc, base, face, distance)
        _remember_click(obj, top, sub)
        return obj
    # The face in the linked object's own (unplaced) frame, read through
    # the copy that was clicked.
    local = gface.transformed(global_placement(linked, top, sub).inverse().toMatrix())
    body = linked if linked.TypeId == "PartDesign::Body" else None
    if body is None:
        parent = linked.getParentGeoFeatureGroup()
        if parent is not None and parent.TypeId == "PartDesign::Body":
            body = parent
    if body is not None:
        if body.Tip is None:
            raise ValueError("The linked Body has no features to push or pull.")
        obj = make_push_pull(doc, body.Tip, local, distance)
    else:
        links = [o for o in linked.InList if _links_to(o, linked)]
        obj = make_push_pull(doc, linked, local.transformed(linked.Placement.toMatrix()), distance)
        new_body = obj.getParentGeoFeatureGroup()
        for link in links:
            link.LinkedObject = new_body
    _remember_click(obj, top, sub)
    return obj


def _linked(obj):
    """What obj shows if it is a Link of any kind (App::Link, an array's
    App::LinkElement, ...), else None. Measured: a click on an array
    element selects the App::LinkElement, which a TypeId check for
    App::Link missed, so the element itself was wrapped into a Body."""
    try:
        linked = obj.getLinkedObject(True)
    except Exception:
        return None
    return linked if linked is not None and linked is not obj else None


def refuse_other_document(target, clicked):
    """Raise ValueError if target is in another document than the clicked
    object. Measured before this: a push through a Link into a library
    document added a Body and a Push/Pull to the library, outside this
    document's undo, and the task panel never opened. Changing another
    file from one of its uses is better done in that file."""
    if target.Document is not clicked.Document:
        raise ValueError(
            f"{target.Label} is in another document ({target.Document.Label}). "
            "Open that document and push or pull it there: from here it would "
            "change another file, outside this document's undo.")


def _links_to(o, target):
    """True for an App::Link (a single Link or a Link array) whose
    LinkedObject is target. Array elements (App::LinkElement) follow their
    array, so they are not retargeted themselves. Measured: comparing
    getLinkedObject(False) missed a Link array, so its elements kept
    showing the old solid."""
    if o.TypeId != "App::Link":
        return False
    lo = getattr(o, "LinkedObject", None)
    if isinstance(lo, tuple):
        lo = lo[0] if lo else None
    return lo is target


def _remember_click(obj, top, sub):
    if top is not None and getattr(obj, "Proxy", None) is not None:
        obj.Proxy.click = (top, sub)
