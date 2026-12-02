# Car package standard, spec 1

This document defines how the look of a car is described for Onroad RC Simulator: which files a car package
contains, how its models are oriented and named, and how a livery is painted. It is written for people who model
a body by hand, and for programs that load or check a package.

- **Spec number:** 1. The number is stored in every class file and manifest as `"spec": 1`.
- **Normative words:** "must" is a rule the validator or the loader depends on. "Should" is advice.
- **Checker:** `tools/validate.py` checks everything in this document that a program can check. Appendix B lists
  its checks.

## 1. Principles

1. **A package is only a look.** It holds models and pictures. It cannot change physics, the collision shape or the
   car setup, so lap times stay comparable whatever body a driver picks.
2. **Dimensions belong to the class, not to the body.** A class (today only `tc10`) fixes the wheelbase, track,
   wheels, the space a body may fill, and the window the livery is projected through. A body must fit its class.
   A car of another size is a new class.
3. **The standard describes files, not tools.** Any modeling program may be used. The generator scripts in
   `cars/*/src/` are only the source of the example cars.
4. **No scripts, no executable content.** A package is data: JSON, glTF binary and PNG (plus an optional JPEG
   preview).

## 2. Coordinates and units

All models use the glTF 2.0 conventions: right-handed, **+Y up**, lengths in **meters**.

| Axis | Direction on the car |
|---|---|
| +X | to the car's right side |
| +Y | up |
| −Z | forward (the nose is at negative Z, the tail at positive Z) |

- **Origin of the body model:** the center of the front axle, at wheel-center height. The rear axle is at
  `z = +wheelbase`.
- **Ground:** the plane `y = ground` of the class (negative, because the origin is above the ground).
- **Origin of the wheel model:** the center of the wheel; its axis of rotation is the X axis.

In Blender (X right, Y forward, Z up) put the front axle at the world origin with the nose toward +Y, and export
glTF with "+Y Up" enabled. The exporter converts the axes.

## 3. Class file

`classes/<id>.json`, checked by `schema/class.schema.json`. All lengths are in meters.

| Key | Meaning |
|---|---|
| `spec` | `1` |
| `id` | Class id, equal to the file name without `.json`. |
| `name` | Display names by language code; `en` is required. |
| `scale` | Scale denominator of the real car (10 for 1/10). Informative. |
| `wheelbase` | Distance between the axles. |
| `half_track` | Distance from the center line to the center of a wheel. Wheels are at `x = ±half_track`. |
| `wheel_radius`, `wheel_width` | Outer radius and overall width of a wheel. |
| `wheel_tolerance` | `radius`, `width`: how far the wheel model may differ from the two values above. |
| `ground` | Height of the ground plane in model coordinates. |
| `footprint` | `length`, `width`: plan size of the collision box the game uses for every body of the class, centered halfway between the axles. Informative: a body much larger or smaller than this will look as if it touches walls too early or too late. |
| `body_envelope` | The space a body may fill, see 5.5. `front`: reach ahead of the front axle; `length`: from that front edge backwards; `width`: symmetric about the center line; `height` and `clearance`: top and bottom above the ground; `shell_bottom_max`: the lowest point of the painted shell may be at most this far above the ground. |
| `livery_box` | Projection window of the livery, see 6.2. `front`, `length`, `width` as in the envelope; `height`: height of the side, front and rear views above the ground. |
| `livery_atlas` | Size of the livery atlas in pixels. Spec 1 has one layout, `[2048, 2560]`. |

The plan of `body_envelope` must lie inside the plan of `livery_box`, otherwise parts of a body could not be
painted.

Values of `tc10`: wheelbase 0.257, half track 0.0835, wheel radius 0.032 (± 0.0005), wheel width 0.026 (± 0.002),
ground −0.033, footprint 0.37 × 0.20, envelope 0.09 ahead of the front axle, 0.42 long, 0.21 wide, from 0.004 to
0.14 above the ground, shell bottom at most 0.03 above the ground, livery window 0.42 × 0.21 × 0.105 starting
0.09 ahead of the front axle.

In the game the class dimensions come from the physics model. The class file is their published copy; the game
has a test that compares the two.

## 4. Package

A package is one folder, `cars/<id>/`, with a manifest `car.json` and the files the manifest names.

```
cars/tc10-reference/
  car.json
  body.glb
  wheel.glb
  windows.png
  numbers.png
  liveries/default.png
  preview.jpg
  src/                  optional: sources (scripts, .blend); loaders ignore this folder
```

Files that Godot writes next to assets (`*.import`, `*.uid`) may be present; the tools ignore them.

### 4.1 Manifest

`car.json`, UTF-8, checked by `schema/car.schema.json`.

| Key | Required | Meaning |
|---|---|---|
| `spec` | yes | `1` |
| `id` | yes | Package id, equal to the folder name. Lower-case letters, digits and single hyphens, starting with a letter. By convention it starts with the class id. |
| `name` | yes | Display names by language code (`en`, `cs`, `pt-BR`, …); `en` is required. |
| `description` | no | Short texts by language code; `en` is required when the key is present. |
| `version` | yes | Version of the package, `MAJOR.MINOR.PATCH`. |
| `class` | yes | Id of the class the body is made for. |
| `author` | yes | Who made the package. Shown as the attribution. |
| `license` | yes | SPDX license identifier of the package, for example `CC-BY-4.0`. |
| `preview` | no | Picture of the car (`.jpg` or `.png`) for menus and lists. |
| `models.body` | yes | Body model, see section 5. |
| `models.wheel` | yes | Wheel model, see 5.6. |
| `windows` | yes | Window mask, see 6.4. |
| `shell_center` | yes | `[x, y, z]`, see 6.5. |
| `liveries` | yes | One to 16 liveries; the first one is the default. |
| `liveries[].id` | yes | Livery id, unique in the package. |
| `liveries[].name` | no | Display names of the livery. |
| `liveries[].file` | yes | Livery atlas, see 6.1. |
| `liveries[].numbers.atlas` | yes | Race number tiles of this livery, see 6.3. |
| `liveries[].numbers.side`, `.top` | yes | `[x, y]` positions of the number tile, see 6.3. |

Unknown keys are an error, so that a misspelled key is noticed. Keys starting with `x-` are free for private use
and ignored by loaders.

### 4.2 File paths

Paths in the manifest are relative to the package folder, use `/`, contain only letters, digits, `_`, `-`, `.`
and `/`, and never contain `..`. A file must have the extension that matches its content (`.glb`, `.png`, `.jpg`).

## 5. Models

### 5.1 File format

Both models are **glTF 2.0 binary** files (`.glb`) with everything inside:

- one JSON chunk and one binary chunk; exactly one buffer, without a `uri`;
- no images or textures (spec 1 materials are colors and factors only);
- no animations, skins, morph targets, cameras or lights;
- no required extensions; of the optional ones only `KHR_materials_*` are allowed;
- triangle meshes only (primitive mode 4), positions as 32-bit floats, no sparse accessors;
- every primitive with the role `Paint` or `Glass` must have normals. Other primitives should have them.

Texture coordinates and vertex colors may be present; spec 1 does not use them.

### 5.2 Material roles

The loader gives a surface its look by the **name of its material**. A material whose name starts with a role name
has that role; if several role names match, the longest one wins (`Paint2` is not `Paint`). Blender's automatic
suffixes are therefore harmless: `Paint.001` is `Paint`.

| Role | Where | What the loader does with it |
|---|---|---|
| `Paint` | body, required | Painted shell: the paint color chosen in the game, with the livery projected on it (section 6). Drawn two-sided; faces that look into the shell are dark (6.5). |
| `Glass` | body, required | The cabin zone. Same as `Paint`, plus the window mask (6.4): smoked see-through glass where the mask says so, paint and livery elsewhere (roof, pillars). |
| `Paint2` | body | Fixed off-white plastic (wing mounts and similar parts). |
| `Black` | body | Matte black plastic (wing, splitter, mirrors). |
| `Tire` | wheel, required | Tire rubber. |
| `Rim` | wheel, required | White solid wheel disc, drawn two-sided. |
| `Nut` | wheel | Anodized wheel nut. |
| any other name | both | Kept as authored in the glTF file: base color, metallic and roughness factors. Use it for the chassis and other details under the shell. |

Do not start the name of your own material with a role name: `Blackboard` would become `Black`. The colors and
finish of the roles are listed in appendix A.

### 5.3 Node names

Nodes of the body whose name starts with `Chassis` are the hardware under the shell. A ghost car (the translucent
replay of a best lap) hides them and shows everything else in one translucent material. Other node names have no
meaning.

### 5.4 Transforms of painted meshes

The livery, the window mask and the inside test all work with the **positions and normals stored in the mesh**,
not with the node the mesh hangs on. Therefore:

> Every node that carries a mesh with a `Paint` or `Glass` primitive must have an identity transform, and so must
> all its parents. In other words, the accumulated transform from the scene root to that node is the identity.

A scale, rotation or offset left on such an object does not move the body visibly wrong; it silently puts the
livery in the wrong place. In Blender, apply all transforms (Object → Apply → All Transforms) before exporting.
Meshes without `Paint` or `Glass` (chassis, wing, mirrors) may have any transform.

### 5.5 Fit of the body

With `E` = `body_envelope` and `G` = `ground` of the class:

1. **Envelope.** Every vertex of the body model, in car coordinates, must satisfy
   `−E.front ≤ z ≤ E.length − E.front`, `|x| ≤ E.width / 2` and `G + E.clearance ≤ y ≤ G + E.height`.
2. **Shell height.** The lowest vertex of the `Paint` and `Glass` surfaces must be no higher than
   `G + E.shell_bottom_max`. A body that fails this usually has its origin on the ground instead of at wheel-center
   height.
3. **Centered.** The bounding box of the `Paint` and `Glass` surfaces must be centered on the car:
   `|xmin + xmax| ≤ 0.002`, that is, its middle is within 1 mm of the center line.
4. **Wheel wells.** No vertex of the `Paint` and `Glass` surfaces may lie inside a wheel: within `wheel_radius` of
   an axle line (`y = 0`, `z = 0` or `z = wheelbase`) and within `wheel_width / 2` of `x = ±half_track`. A body
   whose origin is shifted along the car fails this, because its wheel arches no longer sit over the wheels.

The front wheels steer and all four move with the suspension, so the arches should leave a few millimeters around
the wheels; the reference body leaves 3.5 mm.

### 5.6 Wheel

`models.wheel` is **one** wheel, used at all four corners.

- Its axis of rotation is the X axis and passes through the origin; the wheel is centered on the origin.
- The outer face (the visible side of the disc) points to **−X**. The loader mounts it unchanged on the left side
  and turned by 180° about Y on the right side.
- Measured over all its vertices, the largest distance from the X axis must equal `wheel_radius` within
  `wheel_tolerance.radius`, and the extent along X must equal `wheel_width` within `wheel_tolerance.width`.
- Roles `Tire` and `Rim` are required, `Nut` is optional.

The game takes the size of the wheel for physics from the class, never from the model. A wheel model that is too
small would hover; too large would sink into the track.

## 6. Livery

A livery is one picture, the **atlas**, that holds five flat views of the car. The loader projects each view
straight onto the painted shell, so a body needs **no UV unwrapping**.

### 6.1 Atlas

An 8-bit RGBA PNG of 2048 × 2560 pixels. Where the atlas is transparent, the paint color shows; where it is
opaque, the sticker shows. Alpha is not premultiplied.

| Region | Pixels (x, y from the top-left corner) | View |
|---|---|---|
| Left side | x 0–2048, y 0–512 | The car seen from its left: nose to the left, roof up. |
| Right side | x 0–2048, y 512–1024 | **Mirrored:** drawn like the left side, nose to the left. Text that should read correctly on the car must be mirrored in the atlas. |
| Top | x 0–2048, y 1024–2048 | The car seen from above, nose to the left; the car's right side is at the top of the region. |
| Front | x 0–1024, y 2048–2560 | The car seen from the front; the car's left side is on the right. |
| Rear | x 1024–2048, y 2048–2560 | The car seen from behind; the car's left side is on the left. |

`templates/<class>/livery-layout.png` shows the regions with the axles, wheel arches and the ground drawn in.

### 6.2 Projection

With `B` = `livery_box` and `G` = `ground` of the class, a point `(x, y, z)` of the shell with the unit normal
`(nx, ny, nz)` takes its color from this atlas pixel:

```
s = clamp((B.front + z) / B.length, 0.001, 0.999)       0 at the front edge of the window, 1 at the rear
h = clamp(1 − (y − G) / B.height,  0.002, 0.998)       0 at the top of the side view, 1 on the ground
a = clamp((B.width / 2 − x) / B.width, 0.001, 0.999)    0 at the car's right edge of the window, 1 at the left

if      ny >  0.55:  top         (2048 · s,  1024 + 1024 · a)
else if nz < −0.5:   front       (1024 · a,  2048 + 512 · h)
else if nz >  0.5:   rear        (2048 − 1024 · a,  2048 + 512 · h)
else if x  >  0:     right side  (2048 · s,  512 + 512 · h)
else:                left side   (2048 · s,  512 · h)
```

The tests are made in this order; the front and rear views clamp `a` to 0.002–0.998. For `tc10` one pixel is
0.205 mm (4876 pixels per meter) in every view.

Consequences worth knowing while painting:

- **Views meet at a hard seam.** Where the surface turns from "side" to "top" (the edge of a fender or of the
  roof) the picture is cut. Keep texts and numbers away from those edges, and make shapes that cross a seam line
  up in both views.
  Where a sticker does cross a seam, a hairline of the paint color can show along it, because each view is
  filtered on its own.
- **Slopes belong to the top view.** A hood, windshield or tailgate that leans back more than about 33° from
  vertical (`ny > 0.55`) is painted from the top region. The front and rear regions reach only the steep faces
  of the nose and the tail.
- **Steep surfaces stretch.** A side view projected on a strongly sloped surface is stretched along the slope.
- **Above the window a view repeats its top row.** The side, front and rear regions cover only `B.height` above
  the ground. On a taller body paint the top row of a side region in the color the pillars should have, and
  avoid faces that point forward or backward up there (give a spoiler a sloped leading edge, so that it belongs
  to the top view): the top row of a region lies next to another region in the atlas and mixes with it when
  the picture is filtered.
- The picture is filtered with mipmaps. Let the color of a sticker bleed a few pixels into the transparent area
  around it, otherwise its edge turns dark at a distance.

### 6.3 Race numbers

In a race every car carries a start number from 1 to 10 on both sides and on the roof. The livery shows a default
number; the game covers it with a tile from the numbers atlas.

- **Numbers atlas:** an 8-bit RGBA PNG of 2240 × 672 pixels, 10 columns × 3 rows of 224 × 224 pixel tiles.
  Column `k` (from 0) holds the number `k + 1`. Row 0 is for the left side, row 1 for the right side (mirrored
  like the right-side region), row 2 for the top.
- **Position:** `numbers.side` is the top-left corner `[x, y]` of the tile inside a side region (so
  `0 ≤ x ≤ 1824`, `0 ≤ y ≤ 288`); the same position is used for both side regions. `numbers.top` is the corner
  inside the top region (`0 ≤ x ≤ 1824`, `0 ≤ y ≤ 800`).
- **Compositing:** the tile is laid over the livery with its own alpha. Make the tile opaque wherever the default
  number of the livery is, so nothing of it stays visible. The front and rear views carry no number.
- The outer 2 % of a tile are not sampled; keep the artwork inside.

The scale of a tile is the scale of the atlas: the tile is the piece of the livery under it, repainted with
another number.

### 6.4 Window mask

`windows` is an 8-bit PNG of 2048 × 1024 pixels, RGB or RGBA, laid out exactly like the **top** region of the
atlas. It is projected straight down onto every `Glass` surface, whatever its slope:

- **red channel** – glass: 255 where the surface is smoked see-through glass;
- **green channel** – frame: 255 where the surface is the dark frame around a pane. The reference car sets
  green on the glass and on a rim about 1.6 mm wide around it;
- blue and alpha are not used.

Where both channels are 0, the `Glass` surface looks like `Paint`, livery included. This is how the roof and the
pillars are made, and why windows can have round corners whatever the mesh looks like. A body without see-through
windows ships a black mask.

Because the mask is seen from above, it cannot shape a pane that stands close to vertical: such a surface covers
only a thin strip of the mask. Give a steep pane its outline with the mesh instead (the edge of the `Glass` zone
is the edge of the pane, as on the side windows of the reference car), or slope it.

### 6.5 Inside of the shell

The shell is drawn two-sided, so that it has an inside when seen through the windows. A face counts as **inside**
when its normal points toward `shell_center`:

```
(nx, ny, nz) · (x − cx,  y − cy,  0.3 · (z − cz)) < 0
```

Inside faces are dark (the paint color at 20 %) and carry no livery, so the mirrored number of the far side is not
seen through the glass. Pick `shell_center` on the center line, about halfway along the cabin and near the floor of
the shell; the reference car uses `[0, −0.005, 0.13]`.

The shell should have a thickness, with inner faces whose normals point inward (Blender: Solidify). A single
sheet works, but then both of its sides show the livery.

The test is made for every `Paint` and `Glass` surface, also on separate parts such as a spoiler: their faces
that look toward `shell_center` are dark too.

## 7. Limits

| What | Limit |
|---|---|
| Triangles in the body model | 80 000 |
| Triangles in the wheel model | 4 000 |
| `models.body` file | 4 MiB |
| `models.wheel` file | 512 KiB |
| Livery atlas file | 4 MiB each |
| Numbers atlas file | 2 MiB each |
| Window mask file | 1 MiB |
| Preview | 512 KiB, at most 1920 pixels wide or high; 1280 × 720 is recommended |
| Liveries in a package | 16 |
| All files named by the manifest together | 32 MiB |

A race shows ten cars at once; the limits follow the reference car (75 720 and 3 796 triangles).

## 8. Versions

- `spec` changes only when existing packages would stop being valid or would look different. Additions that keep
  every valid package valid are made within spec 1 and listed in `CHANGELOG.md`.
- `version` of a package follows semantic versioning: a new shape is a major or minor change, a fixed texture
  a patch.

## 9. Legal rules

A package must be free to distribute:

- **No real brands.** No logos, brand names, team names, sponsor marks or driver names, unless you hold the rights
  and say so in your pull request. Invent your own names. This also holds for a body shape that copies a
  protected design.
- **Fonts** used in a livery must allow redistribution of the rendered text (the reference car uses Inter under
  the SIL Open Font License).
- The `license` in the manifest must be a license you are entitled to give. Packages bundled in this repository
  are CC BY 4.0 (see `CONTRIBUTING.md`).

## 10. Not in spec 1

Planned as later additions, when needed: liveries mapped by UV coordinates instead of projection, different front
and rear wheels, levels of detail, moving parts, textures on chassis materials, other atlas sizes.

## Appendix A: how the reference loader draws the roles

Informative. `godot/` holds the loader the game uses. Colors are sRGB unless noted.

| Role | Look |
|---|---|
| `Paint` | Paint color from the game; roughness 0.22, clear coat 1.0 with roughness 0.05; two-sided. Inside faces: 20 % of the paint color. |
| `Glass` | As `Paint`; on the frame the color goes to linear 0.004; on glass to linear (0.002, 0.0024, 0.003), roughness 0.12, specular 0.35, no clear coat, opacity 0.84. |
| `Paint2` | (0.95, 0.95, 0.97), roughness 0.35. |
| `Black` | (0.03, 0.03, 0.035), roughness 0.75. |
| `Tire` | (0.045, 0.045, 0.05), roughness 0.88. |
| `Rim` | (0.93, 0.93, 0.92), roughness 0.38, two-sided. |
| `Nut` | (0.9, 0.36, 0.06), metallic 1.0, roughness 0.35. |

Sampling: livery and numbers linear with mipmaps and anisotropy, window mask linear with mipmaps, none of them
repeating.

## Appendix B: checks of the validator

`python3 tools/validate.py cars/<id>` checks one package, `--all` every class and package of the repository.
Each finding has a code, a file and a sentence that says what to do. Errors make the package invalid; warnings
do not. The limits of 5.5 are checked with an allowance of 1 µm for rounding.

| Code | Kind | Rule |
|---|---|---|
| `json-syntax` | error | A JSON file cannot be read. |
| `schema` | error | A class file or manifest breaks its schema (3, 4.1). |
| `id-mismatch` | error | `id` differs from the file or folder name (3, 4.1). |
| `class-unknown` | error | The class of the package has no class file (4.1). |
| `class-envelope` | error | The envelope of a class does not fit its livery window (3). |
| `file-missing` | error | A file named by the manifest does not exist (4). |
| `file-type` | error | A file is not what its extension says (4.2). |
| `file-size` | error | A file or the package is larger than its limit (7). |
| `livery-duplicate` | error | Two liveries share an id (4.1). |
| `glb-format` | error | A model is not a readable glTF 2.0 binary file (5.1). |
| `glb-external` | error | A model refers to data outside the file (5.1). |
| `glb-feature` | error | A model uses something spec 1 does not allow (5.1). |
| `normals-missing` | error | A `Paint` or `Glass` primitive has no normals (5.1). |
| `triangles` | error | A model has more triangles than allowed (7). |
| `role-missing` | error | A required role is absent (5.2, 5.6). |
| `role-prefix` | warning | A material name starts with a role name and gets that role, perhaps by accident (5.2). |
| `body-transform` | error | A painted mesh hangs on a node with a transform (5.4). |
| `envelope` | error | The body leaves the envelope of its class (5.5). |
| `shell-height` | error | The painted shell sits too high (5.5). |
| `not-centered` | error | The painted shell is not centered on the car (5.5). |
| `wheel-well` | error | The painted shell reaches into a wheel (5.5). |
| `wheel-radius` | error | The wheel has a wrong radius or is not centered on its axis (5.6). |
| `wheel-width` | error | The wheel has a wrong width or is not centered across (5.6). |
| `wheel-face` | warning | The disc seems to face +X (5.6). |
| `png-format` | error | A picture is not an 8-bit PNG of the right kind (6.1, 6.3, 6.4). |
| `livery-size` | error | A livery atlas has the wrong size (6.1). |
| `numbers-size` | error | A numbers atlas has the wrong size (6.3). |
| `number-tile` | error | A number tile lies outside its region (6.3). |
| `windows-size` | error | The window mask has the wrong size (6.4). |
| `shell-center` | warning | `shell_center` lies outside the painted shell, or the shell has no inner faces (6.5). |
| `preview` | error | The preview is not a JPEG or PNG within the limits (7). |
| `extra-file` | warning | The package holds a file the manifest does not name (4). |
| `bundled` | error | With `--bundled`: a package in this repository lacks a preview or is not CC BY 4.0 (9). |
