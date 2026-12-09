"""Global placement of an object, the way FreeCAD 26.3 and later want it.

FreeCAD 26.3 deprecates GeoFeature.getGlobalPlacement() ("does not handle
Links correctly", removal planned for 27.2). Its replacement,
App.GeoFeature.getGlobalPlacementOf(target, root, subname), asks where an
object is *along a path*: through Links one object can appear in several
places, so "where is it" only has an answer for a given path. Checked on
1.1.4 and 26.3: it exists on both and gives the same placements as the old
call for plain parents (App::Part, PartDesign::Body).

Where Freehand knows the path, from a click (a top-level object and the
sub-path below it, as Gui.Selection.getSelectionEx("", 0) and
view.getObjectInfo give), it passes it, so a click on a Link's copy is
placed where that copy is. Otherwise the path is built from the object's
parent groups (getParentGeoFeatureGroup), which is what the old call did.
"""

import FreeCAD


def path_to(obj):
    """(root, subname): obj's outermost parent group and the dotted path
    from it down to obj ("" when obj is at the top)."""
    chain = [obj]
    parent = obj.getParentGeoFeatureGroup()
    while parent is not None:
        chain.append(parent)
        parent = parent.getParentGeoFeatureGroup()
    chain.reverse()
    return chain[0], "".join(o.Name + "." for o in chain[1:])


def global_placement(obj, root=None, sub=None):
    """obj's placement in global coordinates. root and sub, when given, are
    the clicked top-level object and the sub-path below it (it must pass
    through obj, or be "" when obj is root)."""
    if root is None:
        root, sub = path_to(obj)
    return FreeCAD.GeoFeature.getGlobalPlacementOf(obj, root, sub or "")
