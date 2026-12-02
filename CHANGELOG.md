# Changelog

Changes of the standard, the tools and the bundled cars. The standard has its own number (`spec`); this file
lists what changed within it.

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
