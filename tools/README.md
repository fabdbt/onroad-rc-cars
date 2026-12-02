# tools

## validate.py

Checks class files and car packages against the standard in `SPEC.md` (the checks are listed in its Appendix B).
Python 3.9 or newer, standard library only.

```
python3 tools/validate.py cars/tc10-reference          # one or more package folders
python3 tools/validate.py --all                        # every classes/*.json and every cars/*/
python3 tools/validate.py --all --bundled              # plus the repository rules (CC-BY-4.0, preview present)
```

| Option | Meaning |
|---|---|
| `--all` | Check every class and package of this repository. `--root DIR` uses another repository. |
| `--classes DIR` | Where the class files are. Default: `<package>/../../classes`, then `<package>/../classes`. |
| `--bundled` | Add the rules of packages shipped in this repository: `license` is `CC-BY-4.0` and `preview` is present. |
| `--json` | Print the findings as JSON (`results[].findings[]` with `level`, `code`, `file`, `message`). |
| `-q` | Print only errors and the summary lines. |

Exit codes: `0` no errors (warnings are allowed), `1` at least one error, `2` usage error.

Every finding is one line: `ERROR <code> <file>: <what is wrong, the measured value, the allowed value, what to do>`
or `WARN ...`, followed by a summary line per package. Example:

```
ERROR body-transform bad/body.glb: The node "Body" carries a Paint or Glass mesh but its accumulated transform is not the identity: scale (0.01, 0.01, 0.01), rotation 0.00 degrees, offset (0, 0, 0) m (set on: "Body"). ... In Blender apply all transforms (Object > Apply > All Transforms) and export again; ...
WARN extra-file bad/notes.txt: The file "notes.txt" is in the package but car.json does not name it, ...
FAIL bad: 1 errors, 1 warnings
```

```
OK cars/tc10-reference: 0 errors, 0 warnings
```

The JSON rules come from `schema/*.json`; the validator carries a small checker for exactly the keywords those
files use and refuses a schema with any other keyword. Limits and tolerances are constants at the top of the file.

## Tests

```
python3 -m unittest discover -s tests -v
```

Bad packages are generated in a temporary folder from `cars/tc10-reference`; no fixtures are committed. Every
package in `cars/` and class in `classes/` is checked automatically.
