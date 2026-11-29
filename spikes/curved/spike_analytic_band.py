"""Spike 6b: the "analytic band trimmed by extended neighbours" approach
(pushpull/curved.py) on the same cases as spike_curved_approaches.py, plus
edge cases: large distances, a hole pulled through the plate edge, a D-shaped
partial cylinder, chained ops, and the tangent fillets (expected refusals).

Run: flatpak run --command=FreeCADCmd org.freecad.FreeCAD spike_analytic_band.py
"""
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(os.path.dirname(HERE)))

import FreeCAD as App
import Part

from cases import CASES, expected
from pushpull.curved import curved_push_pull

V = App.Vector


def run(label, solid, face, d, exp=None):
    v0 = solid.Volume
    t = time.perf_counter()
    try:
        r = curved_push_pull(solid, face, d)
    except BaseException as e:
        print(f"  REFUSED {label:22s} d={d:+.2f} {(time.perf_counter() - t) * 1000:7.1f}ms  "
              f"{type(e).__name__}: {e}")
        return None
    ms = (time.perf_counter() - t) * 1000
    vol = r.Volume
    if exp is not None:
        rel = abs(vol - exp) / exp
        verdict = "PASS" if rel < 1e-6 and r.isValid() else "FAIL"
        tag = f"vol={vol:.4f} exp={exp:.4f} relerr={rel:.1e}"
    else:
        verdict = "OK  "
        tag = f"vol={vol:.4f} dV={vol - v0:+.4f} d*A={d * face.Area:+.4f}"
    print(f"  {verdict} {label:22s} d={d:+.2f} {ms:7.1f}ms  valid={r.isValid()} "
          f"solids={len(r.Solids)} faces={len(r.Faces)} {tag}")
    return r


print("=== standard cases ===")
for case, make in CASES:
    for d in ((0.3, -0.3) if case.startswith("bspline") else (1.0, -1.0)):
        s, f = make()
        run(case, s, f, d, expected(case, d))

print("\n=== larger distances ===")
for case, make, d in [("through_hole", None, 4.0), ("through_hole", None, 5.0),
                      ("cyl_boss", None, -4.9), ("cyl_boss", None, -5.0),
                      ("sphere", None, -4.5), ("sphere_cap", None, -2.9),
                      ("torus", None, 6.9), ("torus", None, 7.0), ("cone", None, -1.8),
                      ("countersink", None, 2.0), ("blind_hole", None, -3.0)]:
    make = dict(CASES)[case]
    s, f = make()
    run(case, s, f, d, expected(case, d))

print("\n=== hole pulled out through the plate edge (r 5 -> 17 at 15,15 in a 30x30 plate) ===")
s, f = dict(CASES)["through_hole"]()
run("hole_breakout", s, f, -12.0)

print("\n=== D-shaped partial cylinder (half cylinder r=5 with a flat face through the axis) ===")
d_solid = Part.makeCylinder(5, 10, V(0, 0, 0), V(0, 0, 1), 180)
d_face = [x for x in d_solid.Faces if isinstance(x.Surface, Part.Cylinder)][0]
run("D_half_cyl", d_solid, d_face, 1.0, 3.141592653589793 * 36 * 10 / 2)
run("D_half_cyl", d_solid, d_face, -1.0, 3.141592653589793 * 16 * 10 / 2)

print("\n=== chained: hole r5 -> pull 1 -> pull 1 -> push 0.5 (expect r 6.5) ===")
s, f = dict(CASES)["through_hole"]()
for d in (-1.0, -1.0, 0.5):
    s = run("chain", s, f, d)
    f = [x for x in s.Faces if isinstance(x.Surface, Part.Cylinder)][0]
print("  chain final radius", f.Surface.Radius, "vol", s.Volume, "exp", 9000 - 3.141592653589793 * 6.5 ** 2 * 10)

print("\n=== hole straddling a step (top neighbours at z=10 and z=7, plus the step wall) ===")
stepped = Part.makeBox(30, 30, 10).cut(Part.makeBox(15, 30, 3, V(15, 0, 7)))
stepped = stepped.cut(Part.makeCylinder(4, 10, V(15, 15, 0)))
sf = [x for x in stepped.Faces if isinstance(x.Surface, Part.Cylinder)]
print("  cylindrical faces in stepped part:", len(sf))
for x in sf:
    run("stepped_hole", stepped, x, -1.0)

print("\n=== zero distance ===")
s, f = dict(CASES)["cyl_boss"]()
run("zero", s, f, 0.0)
print("SPIKE_DONE")
