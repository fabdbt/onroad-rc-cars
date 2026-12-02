# Godot 4 loader

Two scripts that draw a car package (see `SPEC.md`) in Godot 4. They are the reference loader of the standard, and
the look of the reference car in Onroad RC Simulator is made by exactly this code.

| File | Class | Responsibility |
|---|---|---|
| `car_pack.gd` | `CarPack` (`RefCounted`) | Reads and checks a manifest and its class file; gives the class dimensions, the names, the livery and number data, and the resources (models, textures) of a package. No scene nodes. |
| `car_model.gd` | `CarModel` (`Node3D`) | Builds the car: body, four wheel pivots, role materials (SPEC 5.2), the paint shader with the livery projection (SPEC 6). Paint color, race number, livery, helpers for viewers. |

The host game adds what is not part of the standard: render layers, a contact shadow, paint palettes, a ghost
material (use `chassis_meshes()` to hide the hardware, SPEC 5.3), recording and moving the car from its physics.
Subclass `CarModel` or wrap it, as you like.

## Mounting

Put the module anywhere under `res://`, for example as a git submodule:

```
git submodule add <module url> cars        # res://cars/ holds godot/, cars/, classes/, ...
```

The module root is the folder that holds `cars/` and `classes/`; `CarPack` derives it from the location of its
own script (the parent of the `godot/` folder). `CarPack.set_root("res://somewhere")` overrides it and clears the
caches; `CarPack.root()` returns it. Packages are read from `<root>/cars/<id>/`, classes from
`<root>/classes/<class>.json`.

The folders `tools/`, `templates/`, `tests/`, `schema/` and `cars/*/src/` carry a `.gdignore` file, so Godot does
not import their pictures and scripts. Open the project once in the editor, or run
`godot --headless --path <project> --import` (twice when the first run only registers the new classes), so that
the models and textures are imported.

## Example

```gdscript
var car := CarModel.new()                  # the default package, tc10-reference
add_child(car)
car.set_paint_color(Color(0.05, 0.22, 0.75))
car.set_number(7)                          # 1-10; anything else = the number printed in the livery
car.set_livery(0)                          # packages with several liveries
car.place_wheels_at_rest()                 # wheels at the class positions, for viewers
print(car.pack.display_name("en"), " by ", car.pack.author(), " (", car.pack.license(), ")")
print(car.mesh_instances().size(), " meshes, ", car.chassis_meshes().size(), " of them chassis")
```

Moving the car: set the transform of the node, and of `car.wheels[0..3]` (front left, front right, rear left,
rear right). The frame of the node is the center of the front axle at wheel-center height, -Z forward (SPEC 2).

## Loading and errors

- `CarPack.try_load(id) -> CarPack` never aborts. On any problem (missing or invalid file, unsupported `spec`,
  a wrong or missing key, an unsafe path, a file that cannot be found or imported) it returns `null` and sets
  `CarPack.last_error` to a message with the file path. Use it for packages that may be broken, for example
  user-supplied ones. `CarPack.try_class(id)` does the same for a class file (empty Dictionary on error).
  Pass the result to `CarModel.new(pack)`.
- `CarPack.get_pack(id)` and `CarPack.car_class(id)` are cached loaders for packages shipped with the
  application. On a problem they call `push_error` and `OS.crash` with the same message: there are no silent
  default values. `CarModel.new("id")` uses `get_pack`.
- Both read the keys they use and require `spec` to be 1. Unknown keys are ignored: the validator
  (`tools/validate.py`) is strict, the loader is lenient.

## Import settings the look depends on

Godot writes an `.import` file next to every asset. This repository carries them for the bundled cars, written
for the mount at `res://cars/` that Onroad RC Simulator uses, so that a fresh clone imports with the right settings
and stays clean. Mounted elsewhere, Godot rewrites the paths in them on import and keeps the `uid` and the
`[params]`. A contributed car may come without them; they are added when the car is bundled. A car imported
without them gets Godot's defaults (no mipmaps on the livery) and does not look as intended. The look depends on
these parameters:

| File | Setting |
|---|---|
| Livery atlas (`liveries/*.png`) | `mipmaps/generate=true`, `compress/mode=0` (lossless) |
| Window mask (`windows.png`) | `mipmaps/generate=true`, `compress/mode=0` |
| Numbers atlas (`numbers.png`) | `mipmaps/generate=false`, `compress/mode=0` |
| `body.glb`, `wheel.glb` | default scene import (importer `scene`, no parameter changed) |

All textures keep `process/fix_alpha_border=true` and `detect_3d/compress_to=1` (Godot's defaults). The shader
samples with mipmaps and anisotropic filtering where the SPEC says so; sampling needs the mipmaps above. Set the
parameters in the editor's Import dock (select the file, change, Reimport), or edit the `[params]` section of the
`.import` file.
