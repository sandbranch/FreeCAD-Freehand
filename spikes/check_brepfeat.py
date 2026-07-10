import Part
try:
    from OCC import BRepFeat  # unlikely path in FreeCAD's bundled pivy/OCCT bindings
except Exception as e:
    print("OCC.BRepFeat not importable:", e)

# FreeCAD exposes Part.BRepFeat? check
print([x for x in dir(Part) if 'Feat' in x or 'Prism' in x])
