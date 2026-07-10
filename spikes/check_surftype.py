import Part
cyl = Part.makeCylinder(5, 10)
for f in cyl.Faces:
    print(f.Surface.TypeId, round(f.Area, 2))
