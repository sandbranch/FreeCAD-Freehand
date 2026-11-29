import Part, FreeCAD
print("FC", FreeCAD.Version()[:4])
print("Shape offset/thick/defeat:", [x for x in dir(Part.Shape) if any(k in x.lower() for k in ("offset","thick","defeat","replace","reshape","sew","fix"))])
print("Part submods:", [x for x in dir(Part) if x[0].isupper() and not x.startswith("Geom")][:80])
import inspect
for n in ("makeOffsetShape","makeThickness","defeaturing","replaceShape"):
    f=getattr(Part.Shape,n,None)
    print(n, f.__doc__[:900] if f is not None and f.__doc__ else None)
    print("----")
try:
    import OCC; print("pythonocc present")
except Exception as e: print("no OCC", e)
try:
    import OCP; print("OCP present")
except Exception as e: print("no OCP", e)
print("BRepOffsetAPI:", dir(Part.BRepOffsetAPI))
print("BRepFeat:", dir(Part.BRepFeat))
print("PROBE_DONE")
