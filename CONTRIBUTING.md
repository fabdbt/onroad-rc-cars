# Contributing

Thank you for making a body. This page says what a contribution must meet and what you agree to by sending it.

## Language

Everything in this repository is in English: documents, comments, names in code, commit messages, issues.
Display names of cars may carry more languages in `car.json`.

## License of contributions

- You keep the authorship of what you make.
- Code, schemas and documents you contribute are licensed under the MIT license ([`LICENSE`](LICENSE)).
- Car packages (models, liveries, previews) and templates are licensed under CC BY 4.0
  ([`LICENSE-ASSETS`](LICENSE-ASSETS)); `car.json` of a bundled package says `"license": "CC-BY-4.0"` and names
  you in `author`.
- By opening a pull request you confirm that the work is yours, or that you have the right to give it under these
  licenses.

## No real brands

A package must not contain logos, brand names, team names, sponsor marks or driver names, and must not copy
a protected body design, unless you hold the rights and say so in the pull request. Invent your own names and
shapes. Fonts used in a livery must allow redistribution of the rendered text.

## Checklist for a new or changed car

- [ ] The package is in `cars/<id>/` and `id` in `car.json` equals the folder name.
- [ ] `python3 tools/validate.py --bundled cars/<id>` reports no errors, and you looked at every warning.
- [ ] `car.json` has `author`, `license` (`CC-BY-4.0`), `version` and a `preview` picture.
- [ ] The livery has no cut texts or numbers where two views meet ([`SPEC.md`](SPEC.md) 6.2).
- [ ] Race number tiles cover the default number completely on both sides and on the roof.
- [ ] No real brands, see above.
- [ ] Sources (a `.blend` file, scripts) are welcome in `cars/<id>/src/`, but not required.
- [ ] Godot `.import` files are not needed; they are added when the car is bundled with the game
  ([`godot/README.md`](godot/README.md)).

## Changes to the standard, the validator or the loader

Open an issue first and describe the case the change is for. A change of the standard touches `SPEC.md`, the
schemas, `tools/validate.py`, its tests, the loader in `godot/` and the templates together, and gets a line in
`CHANGELOG.md`. A change that would make a valid package invalid, or draw it differently, needs a new spec number.

Before you send code:

```
python3 tools/validate.py --all --bundled
python3 -m unittest discover -s tests
```

## Review

The same two commands run on every pull request. A maintainer then looks at the body in the game: liveries
across view seams, race numbers, the inside of the shell seen through the windows, and the ghost car.
