"""
Follow-up to spike_prism.py: does BRepFeat_MakePrism cost grow as the base
shape accumulates feature history (repeated prior push-pulls), which is the
realistic case after an editing session rather than a single op on a fresh box?

Run with: /snap/bin/freecad.cmd spike_prism_scaling.py
"""
import time
import Part

def face_by_normal(shape, target, tol=0.99):
    candidates = [f for f in shape.Faces if f.normalAt(0, 0).dot(target) > tol]
    candidates.sort(key=lambda f: f.Area, reverse=True)
    return candidates[0]

def push(shape, face, distance):
    direction = face.normalAt(0, 0)
    mp = Part.BRepFeat.MakePrism()
    mp.init(shape, face, face, direction, 1, True)
    mp.performUntilHeight(face, distance)
    return mp.shape()

import FreeCAD as App
# Alternate pushing two orthogonal faces so the shape actually accumulates
# topological complexity (a staircase), instead of collapsing back into a
# simple box the way repeatedly pushing the same coplanar face would.
normals = [App.Vector(0, 0, 1), App.Vector(1, 0, 0)]

shape = Part.makeBox(40, 40, 5)
print(f"start: faces={len(shape.Faces)} valid={shape.isValid()} vol={shape.Volume:.1f}")

results = []
for i in range(15):
    target = normals[i % 2]
    f = face_by_normal(shape, target)
    t0 = time.perf_counter()
    shape = push(shape, f, 2.0)
    dt = time.perf_counter() - t0
    results.append((i, dt, len(shape.Faces), shape.isValid()))
    print(f"step {i:2d}: {dt*1000:6.2f} ms  faces={len(shape.Faces):3d}  "
          f"valid={shape.isValid()}  vol={shape.Volume:.1f}")

first_5 = sum(r[1] for r in results[:5]) / 5
last_5 = sum(r[1] for r in results[-5:]) / 5
print(f"\navg first 5 steps: {first_5*1000:.2f} ms   avg last 5 steps: {last_5*1000:.2f} ms"
      f"   ratio: {last_5/first_5:.2f}x")
print("all valid:", all(r[3] for r in results))
