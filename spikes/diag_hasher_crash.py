"""Minimal repro of a FreeCAD 1.1.1 crash: calling Part.Shape.setElementName()
on a shape with no attached Hasher segfaults the entire FreeCAD process
(confirmed via the crash backtrace when run under freecadcmd - a null-deref
in Data::ElementMap::addName, not a catchable Python exception). Explicitly
attaching a valid, borrowed Hasher first does NOT avoid the crash either
(see CLAUDE.md Spike 5) - this isn't a hasher-initialization mistake on the
caller's side, it's a crash in FreeCAD's own code for this call pattern.

Kept as a minimal repro in case this is worth filing as a FreeCAD bug
report. Do not build PushPull functionality on setElementName/TNP
element-map manipulation from a scripted FeaturePython without evidence
this is fixed in a newer FreeCAD version - see CLAUDE.md Spike 5.

Run with: flatpak run --command=freecadcmd org.freecad.FreeCAD spikes/diag_hasher_crash.py
Expect: process segfaults before printing the final line.
"""
import sys
import Part

s = Part.makeBox(10, 10, 10)
print("Hasher before:", s.Hasher)
sys.stdout.flush()
print("about to call setElementName - expect a segfault here")
sys.stdout.flush()
s.setElementName("Face1", "Foo")
print("setElementName succeeded without crashing - if you see this, the bug may be fixed")
sys.stdout.flush()
