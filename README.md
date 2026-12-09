# Freehand

[![Test](https://github.com/sandbranch/FreeCAD-Freehand/workflows/Test/badge.svg)](https://github.com/sandbranch/FreeCAD-Freehand/actions/workflows/test.yml)

Freehand manipulation of objects for [FreeCAD](https://www.freecad.org/): shape a solid directly, the way a craftsperson works freehand, without first declaring a sketch, a plane and constraints. Every gesture writes an ordinary feature into FreeCAD's parametric tree, so the result stays native and editable like any hand-built PartDesign model.

The first tool is **Push/Pull**: select a face on any solid and push or pull it to add or remove material.

**Status: an experiment.** Freehand explores how far SketchUp-style direct modelling can go *inside* FreeCAD while every gesture still writes ordinary parametric features. It works and is tested in a real FreeCAD GUI, but it hasn't been used outside of development yet, and it may change in any direction. If what you want is a standalone SketchUp-style modeller, look at [IngeTrazo](https://ingetrazo.com/en/) (open source, GPL-3.0). Freehand is for when you are already in FreeCAD and want your quick shaping to stay native PartDesign. See [CLAUDE.md](CLAUDE.md) for the full technical log, decisions, and open questions.

## What it does today

- **Click and drag:** with nothing selected, press **Push/Pull Face** to enter Push/Pull mode. Drag any face and it follows the mouse, previewing live; release to apply. While dragging, the face snaps flush to a corner, a parallel edge or face, or (for a round face) a coaxial circle under the cursor, and the snapped element is highlighted. Click a face without dragging and a small distance box opens next to it, at 0; nothing moves until you type a value. Enter applies, Esc cancels. Esc (or Close in the task view) ends the mode. Works with every FreeCAD navigation style; the view still rotates and pans as usual.
- **Dragging the same face again** adjusts the Push/Pull you just made instead of adding another one, so a few drags to get a face right leave one feature in the tree. Drag it all the way back and the feature is removed.
- **Move:** press **Move**, then drag any object. It slides in the plane of the face you grab and snaps the grabbed point onto corners, edge midpoints and edges of other objects (grab near a corner to move by that corner, so corner-to-corner placement is exact). Click an object instead to type an X, Y and Z offset. Anything inside a Body moves as the whole Body. Each move is one undo step.
- Or select a face on any solid (a bare `Part::Feature` or an existing `PartDesign::Body`) first and run **Push/Pull Face** for the full task panel.
- **Planar faces** are extruded or cut along their normal.
- **Cylindrical, conical, spherical and toroidal faces** are offset along their normal while the neighbouring faces stay where they are and are extended or trimmed to meet them: widen or shrink a hole, resize a boss or a cone, grow a dome. A hole pulled by 1.5 mm gets a radius 1.5 mm larger; a cone's end caps stay flat.
- Enter a distance in the Push/Pull task panel: positive pushes (adds material), negative pulls (removes material). The model updates live as you type or scroll the value; OK keeps it, Cancel leaves the model as it was. If a distance can't give a valid solid, the panel says why and OK waits until you fix it.
- **Up to:** with the panel open, click a vertex, an edge or a face anywhere in the model and the distance is set so the face passes through it. A flat face goes flush with a vertex or anything parallel; a round face (hole, boss, cone, sphere, torus) takes its new radius from a vertex or anything coaxial, such as a circle or another cylinder.
- **Snap to grid:** tick it in the panel and the scroll wheel, arrow keys and spin arrows step the distance from grid line to grid line (7.3 steps up to 10 on a 5 mm grid). Typed values and Up to picks stay exact. The grid step starts from Draft's grid spacing and is remembered.
- Each push/pull is one undo step, and double-clicking it in the tree reopens the panel to change the distance, like a Pad or Pocket.
- **Plain shapes stay plain.** Pushing a face of one of FreeCAD's basic Part shapes changes the shape's own dimensions: a box's Length, Width or Height; a cylinder's Height or Radius; a cone's two radii (its side; a pointed cone's tip moves along the axis); a whole sphere's Radius; a whole torus's tube radius. A face on the bottom or the -X / -Y side also moves the object, so the opposite face stays put. No Body, no copies, nothing hidden; the dimensions stay editable in the object's properties. The result is exactly the solid the Body path would give (checked in CI). A dimension bound to an expression, a cone's flat end (pushed straight out, which a cone can't hold), a partial sphere or torus, and the cut face of a half cylinder use the Body path below.
- **Links:** pushing a face on a Link copy changes what it links to, so every copy follows (like SketchUp's components). A linked Body gets the new feature; any other linked solid is wrapped into a Body and its Links are pointed at that Body. Distances, Up to and snapping are measured from the copy you clicked. This includes Links inside App::Part containers, Links with LinkTransform and Link arrays. A Link to an object in another document is refused: open that document and push it there.
- On any other solid the result is a real `PartDesign::Body`/Tip feature, tree-editable like any native Pad or Pocket, not a separate, parallel representation. If the solid you picked wasn't already in a Body, Freehand wraps it into one automatically.

## What it deliberately doesn't do (yet)

- **Snapping is to what's under the cursor.** Hover a corner, edge or face to snap to it; there are no inference lines or guide points (midpoints, axes) as in SketchUp yet.
- **No fillets, slot ends or free-form (B-spline) faces.** A face that meets its neighbour tangentially (a fillet, the round end of a slot) has no well-defined "move this face, keep the neighbours" result; change the radius in the feature that made it. B-spline faces are refused because none of the OCCT routes tried handled them reliably (see CLAUDE.md, Spike 6). Both are refused with a clear message rather than producing wrong geometry.
- **Not in the FreeCAD Addon Manager yet.** See Installation below for the current manual method.

## Installation

Freehand isn't listed in FreeCAD's Addon Manager yet. Until it is, install it by hand:

1. Clone this repository somewhere on disk.
2. Put it in your FreeCAD user `Mod` folder, as a copy or a symbolic link (a link keeps it up to date with the clone). In FreeCAD's Python console, `App.getUserAppDataDir()` shows where that folder is; note that each FreeCAD version has its own (for example `.../FreeCAD/v1-1/` and `.../FreeCAD/v26-3/`). For the Flatpak on Linux:
   `ln -s /path/to/FreeCAD-Freehand ~/.var/app/org.freecad.FreeCAD/data/FreeCAD/v26-3/Mod/Freehand`
3. Restart FreeCAD and select **Freehand** from the workbench list.

## How to use it

![Dragging the green slab's top face up: it snaps flush with the blue block's corner, and the distance shows next to the cursor](docs/images/push-pull-drag.png)

**Push/Pull a face:**

1. Select **Freehand** in the workbench list. Make sure nothing is selected (click empty space), then press **Push/Pull Face**.
2. Press on a face and drag. The face follows the mouse, and the distance shows next to the cursor. Move the cursor over a corner or edge of anything else to land flush with it (the panel and the label say what it snapped to). For a face that points straight at you, moving the mouse up pushes it out.
3. Release to apply. Drag the same face again to adjust it; drag it back to where it started to undo the change.
4. Or click a face without dragging, type a distance in the small box (`12`, `0.5 in`, `-3`), and press Enter. Esc cancels.
5. Press Esc (or Close in the task view) when you're done.

**Move an object:** press **Move**, then drag an object. It slides along the face you grabbed and snaps its corner to corners and edges of other objects. Click it instead to type an X, Y and Z offset.

**Undo:** every drag, click-and-type or move is one Ctrl+Z.

**Snap to grid:** tick it in the task view to make drags land on whole grid steps when nothing else is snapped.

**With the full panel** (exact values, Up to, editing later):

1. Open or create a document with a solid (a `Part::Box`, an existing `PartDesign::Body`, anything).
2. Select a planar, cylindrical, conical, spherical or toroidal face in the 3D view.
3. Run **Push/Pull Face** (toolbar or Freehand menu).
4. In the task panel, enter a distance (units and arithmetic such as `0.25 in` or `2*3 mm` work). The model previews live. Positive moves the face outward (adds material), negative moves it inward (removes material).
   Or click a vertex, edge or face anywhere in the model to move the face through it: anything parallel for a flat face, anything coaxial (or a point) for a round one.
5. Press OK to keep it or Cancel to discard it. Double-click the feature in the tree later to change the distance.

## Why this exists

FreeCAD's native PartDesign workflow requires pre-declaring a sketch and plane before any geometry exists, and every edit recomputes the downstream feature tree: powerful, but slow for rough massing and exploratory shape work. Freehand is meant as a fast, low-ceremony complement to that workflow, not a replacement for it: its output is ordinary, tree-editable PartDesign geometry that the rest of FreeCAD (and anyone reviewing your model) can work with normally.

## Contributing / technical details

[CLAUDE.md](CLAUDE.md) is the project's working log: architecture decisions, spikes that de-risked the core OCCT mechanic before any UI was built, known dead ends (including a confirmed FreeCAD 1.1.1 crash in its topological-naming API; read this before touching face-naming/element-map code), and open questions. Read it before making non-trivial changes.

## License

LGPL-2.1-or-later. See [LICENSE](LICENSE).
