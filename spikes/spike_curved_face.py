"""
Follow-up to Spike 1/2: push-pull on curved faces (CLAUDE.md Open Question).

BRepFeat_MakePrism sweeps a profile along a single gp_Dir - fine for a planar
face (one normal), questionable for a curved face (normal varies across the
face). Hypothesis: MakePrism will either misbehave or only correctly handle
the "extrude along axis" case, and the real curved push-pull primitive is a
true offset operation (Part.Shape.makeOffsetShape), which grows/shrinks a
face along its local normal everywhere rather than sweeping it in one direction.

Run with: /snap/bin/freecad.cmd spike_curved_face.py
"""
import time
import Part
import FreeCAD as App

def cyl_side_face(shape):
    # cylindrical faces have zero Gaussian curvature but nonzero mean curvature;
    # simplest robust check: not planar (Part.Face has a Surface type string)
    for f in shape.Faces:
        if f.Surface.TypeId == 'Part::GeomCylinder':
            return f
    raise RuntimeError("no cylindrical face found")

cyl = Part.makeCylinder(5, 10)  # radius 5, height 10
side = cyl_side_face(cyl)
print("side face type:", side.Surface.TypeId, "area:", round(side.Area, 2))
print("cylinder volume before:", round(cyl.Volume, 3))

print("\n=== attempt 1: BRepFeat_MakePrism on the curved side face ===")
# Pick a single direction - the only sensible candidate is the radial direction
# at one sample point, since there's no single "normal" for the whole face.
sample_normal = side.normalAt(0, 0)
print("sample normal at (0,0) param:", sample_normal)
try:
    t0 = time.perf_counter()
    mp = Part.BRepFeat.MakePrism()
    mp.init(cyl, side, side, sample_normal, 1, True)  # fuse=1, push outward
    mp.performUntilHeight(side, 2.0)
    result = mp.shape()
    dt = time.perf_counter() - t0
    print(f"status=ok  {dt*1000:.2f}ms  valid={result.isValid()}  "
          f"faces={len(result.Faces)}  vol={result.Volume:.3f}")
    # A *correct* uniform radial push-pull of a r=5 cylinder by +2 should give
    # a cylinder of r=7 (if it grew uniformly), volume = pi*49*10 = 1539.4.
    # If MakePrism instead did a literal directional sweep, expect something
    # asymmetric / not simply a bigger cylinder.
    print(f"  (uniform-growth reference volume would be ~{3.14159*49*10:.1f} "
          f"for comparison; a directional sweep won't match this)")
except Exception as e:
    print("status=exception:", e)

print("\n=== attempt 2: true offset via Shape.makeOffsetShape ===")
try:
    t0 = time.perf_counter()
    offset_shape = cyl.makeOffsetShape(2.0, 0.01, fill=True)
    dt = time.perf_counter() - t0
    print(f"status=ok  {dt*1000:.2f}ms  valid={offset_shape.isValid()}  "
          f"faces={len(offset_shape.Faces)}  vol={offset_shape.Volume:.3f}")
    print(f"  (uniform-growth reference volume ~{3.14159*49*10:.1f} - "
          f"note this offsets ALL faces of the solid, not just one)")
except Exception as e:
    print("status=exception:", type(e).__name__, e)

print("\n=== attempt 3: offset just the single curved face, then rebuild solid ===")
try:
    t0 = time.perf_counter()
    # makeOffset on a Face grows just that face's underlying surface
    offset_face = side.makeOffsetShape(2.0, 0.01)
    dt = time.perf_counter() - t0
    print(f"status=ok  {dt*1000:.2f}ms  type={offset_face.ShapeType}  "
          f"valid={offset_face.isValid()}")
except Exception as e:
    print("status=exception:", type(e).__name__, e)

print("\n=== timing: single-face offset (the approach that actually worked) ===")
def bench(label, fn, n=20):
    times = []
    for _ in range(n):
        t0 = time.perf_counter()
        fn()
        times.append(time.perf_counter() - t0)
    avg = sum(times) / len(times)
    print(f"{label}: avg {avg*1000:.2f} ms/call over {n} calls (worst {max(times)*1000:.2f} ms)")

def single_face_offset_call():
    c = Part.makeCylinder(5, 10)
    s = cyl_side_face(c)
    s.makeOffsetShape(1.0, 0.01)

bench("Face.makeOffsetShape (single curved face -> open shell)", single_face_offset_call)

print("\nDone.")
