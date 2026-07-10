import Part
print("init doc:")
print(Part.BRepFeat.MakePrism.__init__.__doc__)
try:
    mp = Part.BRepFeat.MakePrism()
except Exception as e:
    print("no-arg ctor failed:", e)
