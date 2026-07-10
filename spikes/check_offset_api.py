import Part
print("Shape methods with 'ffset':", [x for x in dir(Part.Shape) if 'ffset' in x.lower()])
print("Part module funcs with 'ffset':", [x for x in dir(Part) if 'ffset' in x.lower()])
print("Face methods with 'ffset':", [x for x in dir(Part.Face) if 'ffset' in x.lower()])
