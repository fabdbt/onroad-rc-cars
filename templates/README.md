# Author templates

Templates for people who make a car package (see `SPEC.md`). One folder per class; today only `tc10`.

| File | For |
|---|---|
| `tc10/livery-layout.png` | Guide for the livery atlas (2048 x 2560), SPEC 6.1 and 6.2 |
| `tc10/windows-layout.png` | Guide for the window mask (2048 x 1024), SPEC 6.4 |
| `tc10/numbers-layout.png` | Guide for the race number atlas (2240 x 672), SPEC 6.3 |
| `tc10/starter.blend` | Blender scene to model a body and a wheel in, SPEC 2, 5 |

## Livery guides

Open `livery-layout.png` in your painting program and keep it on a **locked bottom layer**. Paint your livery on
transparent layers above it. **Hide the guide layer before exporting** the final `liveries/<id>.png`: the guide is
opaque and would cover the paint color of the car.

What the guide shows (all computed from the class file with the formulas of SPEC 6.2):

- the five regions with their view and orientation: left side, right side (mirrored), top, front, rear;
- axle lines (front axle at z = 0, rear axle at z = wheelbase) and wheel circles or rectangles of the class size;
- the ground (bottom edge of the side, front and rear regions) and a height scale in millimeters;
- the center line in the top, front and rear regions;
- the body envelope (orange, dashed) and the line the shell bottom must stay below (violet);
- a 10 mm grid with heavier lines every 50 mm, a scale bar, the pixel density and a sample race number tile
  (224 x 224 px) in the left side region.

Remember: the right-side region is drawn mirrored, so text and numbers on it must be mirrored. Keep texts away from
the places where the views meet (edges of fenders and roof, SPEC 6.2).

`windows-layout.png` is the frame of the top region without the car. Paint the window mask on it: red = glass,
green = frame, black = paint with livery. Export the mask without the guide layer (RGB or RGBA, blue and alpha unused).

`numbers-layout.png` has 10 columns (numbers 1 to 10) and 3 rows (left side, right side mirrored, top) of 224 px tiles.
The tinted outer 2 % of each tile is not sampled; keep artwork out of it.

## Blender starter scene

Open `tc10/starter.blend` (made with Blender 5.2; older versions were not tested). It contains:

- scene units: metric, unit scale 1.0, lengths shown in millimeters; clip start 1 mm and the grid scale of the 3D
  viewports set for a 0.4 m car;
- collection `Guides` (not selectable, wireframe, excluded from renders): ground outline, axle lines, four wheel
  cylinders, the body envelope box, the livery window box, the collision footprint, the center line and
  FRONT/REAR/LEFT/RIGHT labels. All objects are named `GUIDE_...`;
- collection `Body`, empty and active: model here;
- materials `Paint`, `Glass`, `Paint2`, `Black`, `Tire`, `Rim`, `Nut` with fake users (SPEC 5.2);
- a text block `README` with the rules in short form;
- custom properties on the scene (`onroad_class`, `onroad_spec`, the class dimensions) recording what the file was made from.

Axes: X right, Y forward (nose at +Y), Z up, 1 unit = 1 m. The front axle is at the world origin, the rear axle at
Y = -wheelbase, the ground at Z = `ground` of the class. The collision footprint guide is centered halfway between the
axles (SPEC 3).

### Export settings (glTF)

File > Export > glTF 2.0 (`.glb`):

- Format: **glTF Binary (.glb)**.
- Transform: **+Y Up** on.
- Include: **Limit to Selected Objects** (select only the body parts), or **Limit to Active Collection** with `Body`
  active, so that the guides are not exported.
- Mesh: **Apply Modifiers** on, **Normals** on; no UVs or vertex colors needed.
- Materials: export without images (colors and factors only). Animation, skinning, cameras and lights off.

Before exporting, apply all transforms of every `Paint` or `Glass` object (Object > Apply > All Transforms) and
check the result with `python3 tools/validate.py cars/<id>`.

## Regenerating the templates

The templates are produced from the class file, so they can be made for any class:

```
python3 tools/make_livery_template.py classes/tc10.json templates/tc10
Blender -b -P tools/make_blender_template.py -- classes/tc10.json templates/tc10/starter.blend
```

The livery script needs Python 3 with Pillow. Its output is deterministic. `--compress N` (0 to 9, default 9) sets the
PNG compression level and changes the bytes of the files, not the pictures. The Blender script takes an optional
integer after the output path (`... starter.blend 2`); it is stored as `onroad_template_revision` on the scene and
changes the bytes of the file, not its meaning.

The `.blend` is saved in a temporary directory and copied, and path-like settings are reset, so it carries no path
of the machine that made it. The file is saved compressed (zstd); to inspect it for text, decompress it first
(`zstd -d -c starter.blend | grep -a ...`).
