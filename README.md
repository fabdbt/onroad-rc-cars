# Onroad RC cars

Car bodies for [Onroad RC Simulator](https://onroadrc.cz/), a simulator of 1/10 electric touring cars on carpet
and asphalt tracks, and the standard that says how such a body is made.

![Reference touring body](cars/tc10-reference/preview.jpg)

A car here is a **package**: a manifest, two glTF models and a few PNG pictures. A package is only a look. It cannot
change how the car drives, so every driver races the same physics whatever body they pick.

## What is in this repository

| Path | What |
|---|---|
| [`SPEC.md`](SPEC.md) | The standard, spec 1: files, axes and origin, material names, livery layout, limits. |
| `schema/` | JSON Schemas of the manifest (`car.json`) and of a class file. |
| `classes/` | Car classes. A class fixes the dimensions every body of that class shares. Today: `tc10`, the 1/10 touring car. |
| `cars/` | Car packages. `tc10-reference` is the body the game ships. `tc10-hatch` is a second, deliberately different body that tests the standard. `tc10-gt-coupe` is a long-hood endurance GT coupe. The generator scripts of each are in their `src/` folders. |
| `templates/` | A livery layout guide and a Blender starter scene with the axles, wheels and limits of a class drawn in. |
| `tools/validate.py` | Checks a package against the standard. Needs only Python 3. |
| `godot/` | The loader for Godot 4 that the game uses: reads a package and builds the car with its paint shader. |

## Make your own body

You need Blender (or any program that exports glTF), a paint program with layers, and Python 3.

1. **Read the standard.** [`SPEC.md`](SPEC.md) sections 2, 5 and 6 take a quarter of an hour and save a day.
2. **Start a package.** Copy `cars/tc10-reference` to `cars/tc10-<your-name>` and put your `id`, `name`, `author`
   and `version` into its `car.json`. Delete the copied `src/` folder.
3. **Open the starter scene** `templates/tc10/starter.blend`. The guides show the axles, the four wheels, the box
   your body must stay in and the window the livery covers. The front axle is at the origin and the nose points
   to +Y.
4. **Model the shell** around the guides. Cut the wheel arches a few millimeters larger than the wheels and give
   the shell a thickness (Solidify), so that it has an inside.
5. **Name the materials by their role:** `Paint` for the shell, `Glass` for the cabin zone, `Black` for wings and
   mirrors. Details under the shell keep their own materials; put them in an object named `Chassis`.
6. **Apply all transforms and export** `body.glb`: glTF Binary, +Y up, modifiers applied, your objects only. Keep
   the reference `wheel.glb` or model your own wheel around the X axis.
7. **Paint the livery** over `templates/tc10/livery-layout.png` and save it as `liveries/default.png`
   (2048 × 2560, transparent where the paint color should show). The right side is drawn mirrored.
8. **Draw the window mask** over `windows-layout.png` and the race numbers over `numbers-layout.png`. Write the
   two number positions and `shell_center` into `car.json`.
9. **Validate:** `python3 tools/validate.py cars/tc10-<your-name>`. Every message says what is wrong and what to do.
10. **Add a preview picture and open a pull request.** See [`CONTRIBUTING.md`](CONTRIBUTING.md).

To try your body in the game (version 0.71 or later) before you open a pull request, put the package folder into
the `cars` folder of the game's data: in the game menu, My car › Own cars › Open folder. On macOS that is
`~/Library/Application Support/Onroad RC Simulator/cars/<id>/`. Your body then appears under My car › Body, and a
package that does not load is listed under Own cars with the reason. From version 0.72, My car › Car viewer shows the
body from every side, with each livery, paint color and race number, and without the shell to show the chassis. A
maintainer still checks a contributed body in the game during review.

## Licenses

- Scripts, loader, schemas and documentation: MIT, see [`LICENSE`](LICENSE).
- Car models, liveries and templates: CC BY 4.0, see [`LICENSE-ASSETS`](LICENSE-ASSETS).
- The font used by the generators: SIL Open Font License 1.1, see [`tools/fonts`](tools/fonts/README.md).
