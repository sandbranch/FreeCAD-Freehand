import Part
mp = Part.BRepFeat.MakePrism()
print("instance methods:", [x for x in dir(mp) if not x.startswith('__')])
