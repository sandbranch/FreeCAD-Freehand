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


def _shows(o, obj):
    """True if o is obj or a Link (or array element) showing obj."""
    if o is obj:
        return True
    try:
        return o.getLinkedObject(True) is obj
    except Exception:
        return False


def _along_click(obj, root, sub):
    """obj's placement as seen along the click, or None if obj isn't on it.

    getGlobalPlacementOf ignores a Link's LinkTransform (measured on 26.3:
    it gave the Link's own placement, (50, 0, 0), for a copy shown at
    (55, -5, 5) = Link x original). getSubObject(path, retType=3) gives
    the placement that maps the object's own geometry to what is shown, in
    both modes, so it is used here. The deepest object on the path that
    is, or links to, obj is the one clicked (an array element, not the
    whole array)."""
    parts = (sub or "").split(".")[:-1]     # the last part is the element
    found = None
    for i in range(len(parts) + 1):
        prefix = "".join(p + "." for p in parts[:i])
        try:
            o = root.getSubObject(prefix, retType=1) if prefix else root
        except Exception:
            continue
        if o is not None and _shows(o, obj):
            found = prefix
    if found is None:
        return None
    try:
        # "" gives only root's own Placement; "." includes what a Link with
        # LinkTransform adds (measured).
        pl = root.getSubObject(found or ".", retType=3)
    except Exception:
        return None
    return pl if isinstance(pl, FreeCAD.Placement) else None


def global_placement(obj, root=None, sub=None):
    """obj's placement in global coordinates. root and sub, when given, are
    the clicked top-level object and the sub-path below it (it must pass
    through obj, or a Link to it, or be "" when obj is root)."""
    if root is not None:
        pl = _along_click(obj, root, sub)
        if pl is not None:
            return pl
    else:
        root, sub = path_to(obj)
    return FreeCAD.GeoFeature.getGlobalPlacementOf(obj, root, sub or "")
