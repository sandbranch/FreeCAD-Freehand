import Part
mp = Part.BRepFeat.MakePrism()
for name in ['init', 'perform', 'performFromEnd', 'performThruAll', 'performUntilEnd', 'performUntilHeight', 'shape', 'add']:
    method = getattr(mp, name)
    print(f"--- {name} ---")
    print(method.__doc__)
