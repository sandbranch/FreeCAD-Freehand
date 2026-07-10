"""
Investigate PartDesign::Body / PartDesign::FeaturePython's actual contract
before wiring PushPull into it. Push-pull's mechanic (BRepFeat_MakePrism)
already computes the full modified shape in one step, unlike Pad/Pocket
which hand PartDesign a separate Add/Sub tool shape to fuse/cut against
BaseFeature - need to know which pattern PartDesign::FeaturePython actually
expects before designing the integration.

Run with: /snap/bin/freecad.cmd spike_partdesign_feature.py
"""
import FreeCAD as App
import Part

doc = App.newDocument("PDTest")

# Does PartDesign::FeaturePython exist as an instantiable type at all?
try:
    body = doc.addObject("PartDesign::Body", "Body")
    print("Body created OK:", body.TypeId)
except Exception as e:
    print("Body creation FAILED:", e)
    raise SystemExit

try:
    test_obj = doc.addObject("PartDesign::FeaturePython", "TestFeature")
    print("PartDesign::FeaturePython created OK:", test_obj.TypeId)
    print("Properties:", test_obj.PropertiesList)
except Exception as e:
    print("PartDesign::FeaturePython creation FAILED:", type(e).__name__, e)
    test_obj = None

if test_obj is not None:
    doc.removeObject(test_obj.Name)

print()
print("=== Body.newObject / addObject API ===")
print([m for m in dir(body) if 'bject' in m or 'Tip' in m or 'Feature' in m or 'Group' in m])

print()
print("=== a normal solid primitive added to the Body via newObject ===")
box = body.newObject("Part::Box", "Box")
box.Length = 10
box.Width = 10
box.Height = 10
doc.recompute()
print("Body.Tip after newObject Box:", body.Tip.Name if body.Tip else None)
print("Body.Group:", [o.Name for o in body.Group])
print("box in Body.Group:", box.Name in [o.Name for o in body.Group])
print("box.Visibility:", box.ViewObject.Visibility if App.GuiUp else "n/a (no Gui)")

print()
print("=== inspect an actual PartDesign Pad's properties for the Add/Sub contract ===")
# Padding needs a sketch; instead inspect PartDesign::AdditiveBox, a primitive
# feature that (like push-pull) doesn't need a profile sketch - closest analog.
try:
    addbox = body.newObject("PartDesign::AdditiveBox", "AddBox")
    print("AdditiveBox created OK:", addbox.TypeId)
    print("AdditiveBox properties:", addbox.PropertiesList)
    doc.recompute()
    print("AdditiveBox.BaseFeature:", addbox.BaseFeature.Name if addbox.BaseFeature else None)
    print("Body.Tip after AdditiveBox:", body.Tip.Name)
    print("Box (prior tip) visibility:", box.Visibility if hasattr(box, 'Visibility') else 'n/a')
except Exception as e:
    import traceback
    print("AdditiveBox FAILED:")
    traceback.print_exc()

print("Done.")
