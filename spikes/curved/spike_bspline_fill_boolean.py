"""Spike 6c: why fill-band push-pull is not safe on B-spline faces.

The band from Face.makeOffsetShape(d, fill=True) is correct (checked: it lies
on the expected side), but the boolean with the base solid is not: plain and
fuzzy cut change nothing on the loft, and starting the band a hair past the
face (to avoid coincident B-spline surfaces) gives an invalid solid.
Output: spike_bspline_fill_boolean.out
"""
import os, sys
HERE=os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0,HERE); sys.path.insert(0,os.path.dirname(os.path.dirname(HERE)))
import Part
from cases import bspline_loft, bspline_wavy_wall
import freehand.curved as C
for name, mk in (("loft", bspline_loft), ("wavy", bspline_wavy_wall)):
    for d in (0.3, -0.3, 1.0, -1.0):
        s, f = mk()
        exp1 = d * f.Area
        band = f.makeOffsetShape(d, 1e-7, fill=True)
        plain = (s.fuse(band) if d > 0 else s.cut(band)).Volume - s.Volume
        try:
            fz = (s.fuse(band, 1e-4) if d > 0 else s.cut(band, 1e-4)).Volume - s.Volume
        except BaseException as e:
            fz = f"exc {e}"
        eps = 1e-3
        try:
            start = f.makeOffsetShape(-eps if d > 0 else eps, 1e-7).Faces[0]
            band2 = start.makeOffsetShape(d + (eps if d > 0 else -eps), 1e-7, fill=True)
            r = (s.fuse(band2) if d > 0 else s.cut(band2)).removeSplitter()
            ov = f"{r.Volume - s.Volume:+.3f} valid={r.isValid()} solids={len(r.Solids)}"
        except BaseException as e:
            ov = f"exc {e}"
        print(f"{name} d={d:+}: d*A={exp1:+.3f} band={band.Volume:.3f} plain dV={plain:+.3f} fuzzy dV={fz if isinstance(fz,str) else format(fz,'+.3f')} overlap dV={ov}")
print("DBG_DONE")
