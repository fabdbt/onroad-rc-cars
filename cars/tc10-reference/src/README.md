# Generators of the reference car

The published files of this package (`body.glb`, `wheel.glb`, `windows.png`, `numbers.png`,
`liveries/default.png`) are produced by two scripts. They are shipped as the source of the models, not as part
of the package standard.

- `make_body.py` (Blender) builds the body shell, the simplified chassis, the wing, and the wheel and exports
  `body.glb` and `wheel.glb`. Optionally it renders four preview images.
- `make_livery.py` (Python with Pillow) draws the decal atlas `liveries/default.png`, the window mask
  `windows.png`, and the race number tiles `numbers.png`. The livery is an original design with no real brand.

Both scripts read `../car.json` and the class file `../../../classes/tc10.json` (relative to this folder), and
check the positions of the number tiles against `car.json`.

## Regenerate

Run from this folder. Write into a separate output folder first and compare with the published files.

```
Blender -b -P make_body.py -- <package dir> [preview.png | -] [mesh parameter] [output dir]
python3 make_livery.py <package dir> [output dir] [font file]
```

For example (`<package dir>` is `..`):

```
/Applications/Blender.app/Contents/MacOS/Blender -b -P make_body.py -- .. - 14 /tmp/out_body
python3 make_livery.py .. /tmp/out_livery
```

Without an output dir the files are written into the package dir and overwrite the published ones.

- Preview: a path such as `preview.png` makes the body script also render `preview_side.png`, `preview_front.png`,
  `preview_rear.png`, and `preview_top.png`; `-` skips the preview.
- Mesh parameter: an integer `n` (default 14) that sets the number of lengthwise stations of the loft
  (`52 + n mod 7`) and nudges the half width by `n x 10 um`. A different value gives a slightly different
  tessellation of the same shape. The default reproduces the published model.
- Font: by default `tools/fonts/Inter.woff2` of this repository (SIL OFL), found relative to the script.

## Reproducibility

- `make_livery.py` is reproducible byte for byte: the three PNG files it writes are identical to the published
  ones.
- `make_body.py` with the default mesh parameter reproduces `body.glb` byte for byte.
- `wheel.glb` has the same structure and the same length on every run, but Blender may write noise of about 1e-35
  in values that should be exactly zero, so the file is not guaranteed to be identical byte for byte. Compare the
  accessor values numerically instead.
- Bit-exact results depend on the tool versions below; other versions may differ in the last bits.

## Tool versions

Blender 5.2 (5.2.3 LTS) for `make_body.py`; Python 3 with Pillow 11.3 for `make_livery.py`.
