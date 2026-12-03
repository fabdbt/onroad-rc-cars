# Changelog

Changes of the standard, the tools and the bundled cars. The standard has its own number (`spec`); this file
lists what changed within it.

## Unreleased

- Car `tc10-gt-notchback`: a GT3 notchback coupe with an upright cabin, a short trunk, a high wing on swan-neck
  mounts, and the livery "Fluo chevron", with its generator scripts. The standard is unchanged (spec 1).

## 1.1.0 – 2026-12-02

Loader (`godot/car_pack.gd`): packages outside the project, read at run time without import. The standard is
unchanged (spec 1).

- `CarPack.add_source()`, `sources()`, `scan()` and `scan_errors`: extra package folders (for example
  `user://cars`), the ids of the usable packages, one message per skipped package.
- `try_load()` also finds a package in a source (the module's own packages first); such a package has
  `external == true`. Quick checks on file sizes, PNG sizes and the glTF 2.0 header.
- `CarPack.load_resources()`: loads every model and texture of a package now and returns "" or an error message.
  An external package builds its scenes with `GLTFDocument` and its textures with `Image` and `ImageTexture`, with
  the same alpha border fix and mipmaps as the import settings of the bundled cars.
- `get_pack()` never aborts for an external package.

## 1.0.0 – 2026-12-02

First version of the module, the one Onroad RC Simulator mounts as a git submodule.

- Standard, spec 1 (`SPEC.md`): package layout and manifest, class file, axes and origin, material roles, node
  names, fit of the body and the wheel, livery atlas and projection, race numbers, window mask, limits, legal rules.
- Schemas of the manifest and of the class file.
- Class `tc10`, the 1/10 electric touring car.
- Car `tc10-reference`, the body Onroad RC Simulator ships, with its generator scripts.
- Car `tc10-hatch`, a second body of a deliberately different shape that exercises the standard.
- `tools/validate.py` with tests, and a workflow that runs both.
- Templates for `tc10`: livery, window mask and number layout guides, Blender starter scene.
- Loader for Godot 4 (`godot/`): `CarPack` and `CarModel` with the paint shader.
- Godot import settings (`.import` files) of both cars, for the mount at `res://cars/`.
