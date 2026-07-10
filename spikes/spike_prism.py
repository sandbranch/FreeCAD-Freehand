"""
OCCT push-pull spike (see CLAUDE.md "Next step", decided 2026-07-10).

Goal: validate whether Part.BRepFeat.MakePrism (FreeCAD's binding of OCCT's
BRepFeat_MakePrism) is fast enough to call directly on every drag frame, or
whether a cheap non-validating preview + expensive validated commit-on-release
split is actually required.

Run with: /snap/bin/freecad.cmd spike_prism.py
(must live under $HOME - the FreeCAD snap can't see /tmp)
"""
import time
import Part
import FreeCAD as App

def make_test_box():
    return Part.makeBox(10, 10, 10)

def top_face(shape):
    for f in shape.Faces:
        if f.normalAt(0, 0).z > 0.99:
            return f
    raise RuntimeError("no top face found")

def push_pull(shape, face, distance, fuse):
    """One BRepFeat_MakePrism call. fuse=1 adds material (push out),
    fuse=0 removes material (pull in / pocket)."""
    direction = face.normalAt(0, 0)
    if fuse == 0:
        direction = -direction
    mp = Part.BRepFeat.MakePrism()
    mp.init(shape, face, face, direction, fuse, True)
    mp.performUntilHeight(face, distance)
    return mp.shape()

def bench(label, fn, n=30):
    times = []
    for _ in range(n):
        t0 = time.perf_counter()
        result = fn()
        times.append(time.perf_counter() - t0)
    avg = sum(times) / len(times)
    print(f"{label}: avg {avg*1000:.2f} ms/call over {n} calls "
          f"(worst {max(times)*1000:.2f} ms) -> {1/avg:.0f} fps ceiling")
    return result

print("=== single push ===")
box = make_test_box()
face = top_face(box)
pushed = push_pull(box, face, 5.0, fuse=1)
print("push result valid:", pushed.isValid(), "volume:", round(pushed.Volume, 3))

print("\n=== single pull (pocket) ===")
box2 = make_test_box()
face2 = top_face(box2)
pulled = push_pull(box2, face2, 3.0, fuse=0)
print("pull result valid:", pulled.isValid(), "volume:", round(pulled.Volume, 3))

print("\n=== benchmark: BRepFeat_MakePrism called every frame (push) ===")
box3 = make_test_box()
face3 = top_face(box3)
bench("BRepFeat push, repeated on same base", lambda: push_pull(box3, face3, 5.0, fuse=1))

print("\n=== benchmark: naive Part boolean fuse (generic, for comparison) ===")
def naive_push(shape, face, distance):
    direction = face.normalAt(0, 0)
    tool = face.extrude(direction * distance)
    return shape.fuse(tool)

box4 = make_test_box()
face4 = top_face(box4)
bench("Part.fuse (generic boolean) push", lambda: naive_push(box4, face4, 5.0))

print("\n=== benchmark: cheap preview candidate - extrude only, no boolean ===")
def cheap_preview(face, distance):
    direction = face.normalAt(0, 0)
    return face.extrude(direction * distance)

bench("cheap preview (Face.extrude, no fuse/validate)", lambda: cheap_preview(face4, 5.0), n=100)

print("\nDone.")
