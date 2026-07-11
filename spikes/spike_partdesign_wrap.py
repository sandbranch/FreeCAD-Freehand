"""
Follow-up to spike_partdesign_feature.py: how does an EXISTING loose solid
(e.g. a plain Part::Box not created inside any Body) get wrapped into a
PartDesign::Body? This is the "if a user push-pulls a face on a solid that
isn't in a Body yet, PushPull wraps it into one" requirement from CLAUDE.md.

Run with: flatpak run --command=freecadcmd org.freecad.FreeCAD spike_partdesign_wrap.py
"""
import FreeCAD as App
import Part

doc = App.newDocument("WrapTest")

# A loose solid, created OUTSIDE any Body - this is the realistic starting
# point (user drew a Part::Box, or has some other Part::Feature, and never
# put it in a Body).
box = doc.addObject("Part::Box", "Box")
box.Length = 10
box.Width = 10
box.Height = 10
doc.recompute()
print("Loose box created, in any body?", box.getParentGeoFeatureGroup())

body = doc.addObject("PartDesign::Body", "Body")
print("\n=== attempt: body.BaseFeature = box ===")
try:
    body.BaseFeature = box
    doc.recompute()
    print("OK. Body.BaseFeature:", body.BaseFeature.Name if body.BaseFeature else None)
    print("Body.Tip:", body.Tip.Name if body.Tip else None)
    print("Body.Shape valid:", body.Shape.isValid(), "vol:", body.Shape.Volume)
except Exception as e:
    import traceback
    traceback.print_exc()

print("\n=== now add our PartDesign::FeaturePython on top, chained to body.Tip (not box directly) ===")
try:
    prior_tip = body.Tip
    print("body.Tip before chaining (expect auto-created BaseFeature wrapper, not 'Box'):", prior_tip.Name, prior_tip.TypeId)

    pp = doc.addObject("PartDesign::FeaturePython", "PushPull")
    pp.BaseFeature = prior_tip
    body.Group = list(body.Group) + [pp]
    body.Tip = pp

    class DummyProxy:
        def execute(self, obj):
            base_shape = obj.BaseFeature.Shape
            face = None
            for f in base_shape.Faces:
                if f.normalAt(0, 0).z > 0.99:
                    face = f
                    break
            direction = face.normalAt(0, 0)
            mp = Part.BRepFeat.MakePrism()
            mp.init(base_shape, face, face, direction, 1, True)
            mp.performUntilHeight(face, 5.0)
            obj.Shape = mp.shape()

    pp.Proxy = DummyProxy()
    doc.recompute()
    print("OK. pp.Shape valid:", pp.Shape.isValid(), "vol:", pp.Shape.Volume, "(expect 1500)")
    print("Body.Tip:", body.Tip.Name)
    print("Body.Shape (should mirror Tip):", body.Shape.Volume)
    print("box.Visibility:", box.Visibility)
    print("Body.Group:", [o.Name for o in body.Group])
except Exception as e:
    import traceback
    traceback.print_exc()

print("\nDone.")
