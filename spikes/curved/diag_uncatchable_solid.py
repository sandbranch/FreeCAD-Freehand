"""Minimal repro: an exception try/except cannot catch (FreeCAD 1.1.4).

Part.Solid() on a shape with no shell raises "No shells or compsolids found
in shape". Case A calls it on a fresh compound of faces; case B calls it on a
shell that sewShape() turned into a Compound in place. Watch which of the
"caught" lines print before the script aborts.

Observed 2026-11-29 under flatpak FreeCADCmd 1.1.4: NEITHER prints. Case A
already aborts the whole script with only
  Exception while processing file: diag_uncatchable_solid.py [No shells or compsolids found in shape]
so check ShapeType / Shells before calling Part.Solid(); never rely on
try/except around it.
"""
import Part

c = Part.makeCylinder(5, 10)
try:
    Part.Solid(Part.Compound(c.Faces[:2]))
except BaseException as e:
    print("A caught:", type(e).__name__, e)

sh = Part.Shell(c.Faces[:2])
sh.sewShape()
print("B after sewShape, ShapeType =", sh.ShapeType)
try:
    Part.Solid(sh)
except BaseException as e:
    print("B caught:", type(e).__name__, e)
print("DIAG_DONE")
