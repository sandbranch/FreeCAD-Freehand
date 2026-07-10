"""Parametric push-pull feature.

Wraps Part.BRepFeat.MakePrism (validated in spikes/spike_prism.py,
spikes/spike_prism_scaling.py, spikes/spike_prism_failure.py - see CLAUDE.md
Spikes 1-2). v1 is planar-faces-only (see CLAUDE.md "v1 scope"); curved
faces are a separate, harder pipeline (see CLAUDE.md Spike 3) and are out
of scope here.

This is currently a plain Part::FeaturePython, not yet a real
PartDesign::Feature wrapped into a Body/Tip as the architecture notes call
for - that integration is follow-up work, not done in this pass.
"""

import FreeCAD
import Part


class PushPullFeature:
    """Proxy for a Part::FeaturePython object that push-pulls one planar
    face of a BaseFeature shape."""

    def __init__(self, obj, base_feature, face_index, distance):
        obj.addProperty(
            "App::PropertyLink", "BaseFeature", "PushPull",
            "The object whose face is being pushed or pulled"
        ).BaseFeature = base_feature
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

        obj.Shape = result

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
    """Create a new PushPull feature object in doc."""
    obj = doc.addObject("Part::FeaturePython", "PushPull")
    PushPullFeature(obj, base_feature, face_index, distance)
    if FreeCAD.GuiUp:
        ViewProviderPushPullFeature(obj.ViewObject)
        base_feature.ViewObject.Visibility = False
    return obj
