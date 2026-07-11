"""Parametric push-pull feature.

Wraps Part.BRepFeat.MakePrism (validated in spikes/spike_prism.py,
spikes/spike_prism_scaling.py, spikes/spike_prism_failure.py - see CLAUDE.md
Spikes 1-2). v1 is planar-faces-only (see CLAUDE.md "v1 scope"); curved
faces are a separate, harder pipeline (see CLAUDE.md Spike 3) and are out
of scope here.

PushPullFeature is a PartDesign::FeaturePython wrapped into a real
PartDesign::Body/Tip (see CLAUDE.md Spike 4), so its output is a normal
PartDesign object like Pad/Pocket - not a parallel representation.
"""

import FreeCAD
import Part


def _body_and_base_object(base_feature):
    """Return (body, base_object) to chain a new PushPull feature onto.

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
    """
    doc = base_feature.Document
    body = base_feature.getParentGeoFeatureGroup()
    if body is not None and body.TypeId == "PartDesign::Body":
        return body, body.Tip
    body = doc.addObject("PartDesign::Body", "Body")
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
    return body, body.Tip


class PushPullFeature:
    """Proxy for a PartDesign::FeaturePython object that push-pulls one
    planar face of a BaseFeature shape."""

    def __init__(self, obj, base_feature, face_index, distance):
        # BaseFeature is intrinsic to PartDesign::FeaturePython, not a
        # property we add ourselves (see CLAUDE.md Spike 4).
        obj.BaseFeature = base_feature
        obj.addProperty(
            "App::PropertyInteger", "FaceIndex", "PushPull",
            "1-based index of the face on BaseFeature to push/pull"
        ).FaceIndex = face_index
        obj.addProperty(
            "App::PropertyDistance", "Distance", "PushPull",
            "Positive pushes (adds material), negative pulls (removes material)"
        ).Distance = distance
        obj.Proxy = self

    def execute(self, obj):
        base_shape = obj.BaseFeature.Shape
        if not base_shape.Faces or obj.FaceIndex < 1 or obj.FaceIndex > len(base_shape.Faces):
            raise ValueError(f"FaceIndex {obj.FaceIndex} out of range for BaseFeature")
        face = base_shape.Faces[obj.FaceIndex - 1]
        if not isinstance(face.Surface, Part.Plane):
            raise ValueError("PushPull v1 only supports planar faces (see CLAUDE.md Spike 3)")

        distance = obj.Distance.Value
        if distance == 0:
            raise ValueError("Push/pull distance cannot be zero")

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
                "Push/pull distance produced an empty result - try a smaller distance"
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

        obj.Shape = cleaned

    def onChanged(self, obj, prop):
        pass


class ViewProviderPushPullFeature:
    def __init__(self, vobj):
        vobj.Proxy = self

    def attach(self, vobj):
        self.Object = vobj.Object

    def getIcon(self):
        import os
        return os.path.join(os.path.dirname(os.path.dirname(__file__)),
                             "Resources", "icons", "PushPull.svg")

    def __getstate__(self):
        return None

    def __setstate__(self, state):
        return None


def make_push_pull(doc, base_feature, face_index, distance):
    """Create a new PushPull feature object in doc, wrapping base_feature
    into a PartDesign::Body first if it isn't already in one.

    Uses body.newObject() rather than doc.addObject() + manually mutating
    body.Group/body.Tip - the latter creates a working feature (correct
    Shape/BaseFeature chain) but silently skips Body's own C++ bookkeeping
    that drives auto-visibility (hiding the previous Tip, showing the new
    one). newObject() triggers that bookkeeping and also auto-sets
    BaseFeature to the current Tip - see CLAUDE.md Spike 4.
    """
    body, base_object = _body_and_base_object(base_feature)
    obj = body.newObject("PartDesign::FeaturePython", "PushPull")
    PushPullFeature(obj, base_object, face_index, distance)
    if FreeCAD.GuiUp:
        ViewProviderPushPullFeature(obj.ViewObject)
    return obj
