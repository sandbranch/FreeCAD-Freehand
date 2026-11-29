"""Spike 6: curved-face push-pull, approach survey.

For each test solid (cylinder boss, through hole, blind hole, boss on a plate,
cone, countersink, sphere, hemisphere, spherical cap, torus, fillets, B-spline
faces) and each candidate OCCT approach, push (+d, add material) and pull
(-d, remove material) one curved face and record: exception or not, isValid,
single solid, volume vs the analytic "neighbours adjusted" expectation, face
count and time.

Approaches:
  fill    Face.makeOffsetShape(d, fill=True) gives the solid band between the
          face and its offset (lateral walls swept along the face normals),
          then fuse (push) or cut (pull) with the base, then removeSplitter.
  thick   Solid.makeThickness(all faces except the target, d) gives the band
          between the face and its offset, closed laterally by the EXTENDED
          neighbour surfaces (BRepOffsetAPI_MakeThickSolid), then fuse / cut.
          Tried with join=0 (arc) and join=2 (intersection).
  sew     offset the single face (open shell), swap it in for the original
          face, sewShape, make a solid ("replace the face and rebuild").
  replace Shape.replaceShape([(face, offset_face)]) then fix.
  defeat  Shape.defeaturing([face]) on its own, to see what it does.

Run: flatpak run --command=FreeCADCmd org.freecad.FreeCAD spike_curved_approaches.py
"""
import os
import sys
import time
import traceback

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import Part

from cases import CASES, expected

TOL = 1e-7


# ---------------------------------------------------------- approaches
def _clean(shape):
    c = shape.removeSplitter()
    return c.Solids[0] if len(c.Solids) == 1 else c


def _combine(base, band, d):
    return _clean(base.fuse(band) if d > 0 else base.cut(band))


def ap_fill(base, face, d):
    band = face.makeOffsetShape(d, TOL, fill=True)
    return _combine(base, band, d)


def _thick(base, face, d, join):
    others = [f for f in base.Faces if not f.isSame(face)]
    band = base.makeThickness(others, d, TOL, False, False, 0, join)
    return _combine(base, band, d)


def ap_thick_arc(base, face, d):
    return _thick(base, face, d, 0)


def ap_thick_int(base, face, d):
    return _thick(base, face, d, 2)


def ap_sew(base, face, d):
    off = face.makeOffsetShape(d, TOL)
    newface = off.Faces[0]
    others = [f for f in base.Faces if not f.isSame(face)]
    sh = Part.Shell(others + [newface])
    sh.sewShape()
    # Guard: Part.Solid() on a non-shell raises "No shells or compsolids
    # found in shape" in a way that try/except does NOT catch under
    # FreeCADCmd 1.1.4 (the whole script aborts; see dbg_sew.py).
    shells = sh.Shells
    if sh.ShapeType != "Shell" and not shells:
        raise RuntimeError(f"sewing left a {sh.ShapeType} with {len(sh.Faces)} faces and no shell")
    shell = sh if sh.ShapeType == "Shell" else shells[0]
    if not shell.isClosed():
        raise RuntimeError(f"sewn shell is open ({len(shell.Faces)} faces): offset face does not meet its neighbours")
    return Part.Solid(shell)


def ap_replace(base, face, d):
    off = face.makeOffsetShape(d, TOL)
    r = base.replaceShape([(face, off.Faces[0])])
    r.fix(TOL, TOL, TOL)
    return r


def ap_defeat(base, face, d):
    return base.defeaturing([face])


APPROACHES = [("fill", ap_fill), ("thick_arc", ap_thick_arc), ("thick_int", ap_thick_int),
              ("sew", ap_sew), ("replace", ap_replace), ("defeat", ap_defeat)]


def run_one(case, make, apname, fn, d):
    base, face = make()
    v0 = base.Volume
    t = time.perf_counter()
    try:
        r = fn(base, face, d)
    except BaseException as e:  # some Part errors are not Exception subclasses
        return dict(case=case, ap=apname, d=d, ok=False,
                    msg=f"EXC {type(e).__name__}: {str(e).strip()[:90]}",
                    ms=(time.perf_counter() - t) * 1000)
    ms = (time.perf_counter() - t) * 1000
    valid = r.isValid() if not r.isNull() else False
    nsol = len(r.Solids) if not r.isNull() else 0
    vol = r.Volume if nsol else 0.0
    exp = expected(case, d)
    if exp is None:
        # B-spline / fillet: first-order check, delta V ~ d * area
        exp_s = v0 + d * face.Area
        rel = abs(vol - exp_s) / abs(d * face.Area)
        ok = valid and nsol == 1 and rel < 0.1
        tag = f"dV={vol - v0:+.3f} vs d*A={d * face.Area:+.3f} (rel {rel:.2%})"
    else:
        rel = abs(vol - exp) / exp
        ok = valid and nsol == 1 and rel < 1e-6
        tag = f"vol={vol:.4f} exp={exp:.4f} relerr={rel:.1e}"
    return dict(case=case, ap=apname, d=d, ok=ok,
                msg=f"valid={valid} solids={nsol} faces={len(r.Faces)} {tag}", ms=ms)


results = []
for case, make in CASES:
    base, face = make()
    print(f"\n### {case}: base vol={base.Volume:.4f} valid={base.isValid()} faces={len(base.Faces)} "
          f"target={type(face.Surface).__name__} area={face.Area:.3f}")
    for apname, fn in APPROACHES:
        for d in (1.0, -1.0) if not case.startswith("bspline") else (0.3, -0.3):
            try:
                res = run_one(case, make, apname, fn, d)
            except BaseException:
                res = dict(case=case, ap=apname, d=d, ok=False,
                           msg="HARNESS " + traceback.format_exc().splitlines()[-1], ms=0)
            results.append(res)
            print(f"  {'PASS' if res['ok'] else 'FAIL'} {apname:9s} d={d:+.1f} {res['ms']:7.1f}ms  {res['msg']}")

print("\n=== summary: passes per approach (of", len(CASES) * 2, ") ===")
for apname, _ in APPROACHES:
    p = [r for r in results if r["ap"] == apname and r["ok"]]
    print(f"  {apname:9s} {len(p):2d}  ", " ".join(sorted(set(f"{r['case']}{'+' if r['d'] > 0 else '-'}" for r in p))))
print("SPIKE_DONE")
