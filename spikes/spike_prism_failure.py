"""
Follow-up to spike_prism.py / spike_prism_scaling.py: what happens when a
push-pull drag distance is pushed past the point where the result is
geometrically sane? This is the scenario the live-preview/commit split in
CLAUDE.md's architecture notes exists to protect against — if BRepFeat_MakePrism
fails cheaply and catchably, calling it directly per-frame during drag may be
viable; if it hangs, crashes the process, or silently returns garbage, the
cheap-preview-shape split is required.

Run with: /snap/bin/freecad.cmd spike_prism_failure.py
"""
import time
import Part
import FreeCAD as App

def face_by_normal(shape, target, tol=0.99):
    candidates = [f for f in shape.Faces if f.normalAt(0, 0).dot(target) > tol]
    candidates.sort(key=lambda f: f.Area, reverse=True)
    return candidates[0]

def attempt_pull(shape, face, distance):
    """fuse=0 removes material, direction reversed (into the solid)."""
    direction = -face.normalAt(0, 0)
    t0 = time.perf_counter()
    try:
        mp = Part.BRepFeat.MakePrism()
        mp.init(shape, face, face, direction, 0, True)
        mp.performUntilHeight(face, distance)
        result = mp.shape()
        dt = time.perf_counter() - t0
        valid = result.isValid()
        vol = result.Volume if valid or result.Faces else None
        return ("ok", dt, valid, vol, len(result.Faces) if result.Faces else 0)
    except Exception as e:
        dt = time.perf_counter() - t0
        return ("exception", dt, str(e), None, None)

print("=== pull distance sweep on a 10x10x10 box (height 10, so >=10 is degenerate) ===")
for distance in [1.0, 5.0, 9.0, 9.9, 9.99, 10.0, 10.01, 12.0, 20.0, 100.0]:
    box = Part.makeBox(10, 10, 10)
    face = face_by_normal(box, App.Vector(0, 0, 1))
    status, dt, valid, vol, nfaces = attempt_pull(box, face, distance)
    print(f"distance={distance:7.2f}  status={status:10s}  {dt*1000:6.2f} ms  "
          f"valid={valid}  vol={vol}  faces={nfaces}")

print("\n=== zero / near-zero distance ===")
for distance in [0.0, 1e-6, -1.0]:
    box = Part.makeBox(10, 10, 10)
    face = face_by_normal(box, App.Vector(0, 0, 1))
    status, dt, valid, vol, nfaces = attempt_pull(box, face, distance)
    print(f"distance={distance!r:>10}  status={status:10s}  {dt*1000:6.2f} ms  "
          f"valid={valid}  vol={vol}  faces={nfaces}")

print("\n=== self-intersection via pulling two opposing faces to collide ===")
# Push top face down (pull) far enough to pass through a prior pull from the
# bottom face, i.e. try to make the solid cross itself.
box = Part.makeBox(10, 10, 10)
top = face_by_normal(box, App.Vector(0, 0, 1))
status, dt, valid, vol, nfaces = attempt_pull(box, top, 6.0)
print(f"first pull (top, 6.0): status={status} valid={valid} vol={vol} faces={nfaces}")
if status == "ok":
    box2 = None
    # reconstruct shape object properly since attempt_pull discarded it
    direction = -top.normalAt(0, 0)
    mp = Part.BRepFeat.MakePrism()
    mp.init(box, top, top, direction, 0, True)
    mp.performUntilHeight(top, 6.0)
    box2 = mp.shape()
    bottom = face_by_normal(box2, App.Vector(0, 0, -1))
    status2, dt2, valid2, vol2, nfaces2 = attempt_pull(box2, bottom, 6.0)
    print(f"second pull (bottom, 6.0, should collide with first): "
          f"status={status2} {dt2*1000:.2f}ms valid={valid2} vol={vol2} faces={nfaces2}")

print("\n=== timing: does a failing/degenerate call cost more or less than a normal one? ===")
def bench(label, fn, n=20):
    times = []
    for _ in range(n):
        t0 = time.perf_counter()
        fn()
        times.append(time.perf_counter() - t0)
    avg = sum(times) / len(times)
    print(f"{label}: avg {avg*1000:.2f} ms/call over {n} calls (worst {max(times)*1000:.2f} ms)")

def normal_call():
    box = Part.makeBox(10, 10, 10)
    face = face_by_normal(box, App.Vector(0, 0, 1))
    attempt_pull(box, face, 5.0)

def degenerate_call():
    box = Part.makeBox(10, 10, 10)
    face = face_by_normal(box, App.Vector(0, 0, 1))
    attempt_pull(box, face, 100.0)

bench("normal pull (distance=5)", normal_call)
bench("degenerate pull (distance=100, thru-all)", degenerate_call)

print("\nDone.")
