# Onroad RC cars – rules for Claude

What the repository is and how it is laid out: `README.md`. The standard: `SPEC.md`. This file holds the working
rules.

## Before you start

- This module belongs to the game Onroad RC Simulator (a separate, private repository). The game mounts this
  repository as a git submodule on a fixed tag and uses `godot/`, `classes/` and `cars/` straight from it. A change
  here changes the game at its next tag bump.
- The maintainer's skills for the game (kept outside both repositories) also hold the content checks that every
  file and every commit of this repository must pass, history included. If those skills are not available, do not
  commit or push; ask the maintainer.
- The maintainer communicates in Czech. Everything committed here is in American English: documents, comments,
  identifiers, validator messages, commit messages.

## Publishing

- Never change the visibility of the repository and never publish anything from it elsewhere. Making it public is
  a separate step that happens only on the maintainer's explicit instruction.
- Commit and push only when asked. Use the repository's local git identity (the GitHub noreply address); never
  commit with another e-mail address.
- The history must stay clean: check content before the commit, not after. Do not rewrite pushed history.

## The standard

- `SPEC.md`, `schema/`, `tools/validate.py`, `tests/`, `godot/` and `templates/` describe the same rules. Change
  them together and add a line to `CHANGELOG.md`.
- Within one spec number a valid package must stay valid and must look the same. Anything else is a new spec.
- The validator reads its JSON rules from `schema/`; do not copy them into code. It uses the Python standard
  library only.
- A package is data. No scripts or executable content outside `src/`, and loaders never read `src/`.

## Cars

- No real brands, logos, teams, sponsors or driver names; neutral texts only. Fonts must be free to redistribute.
- The files of `cars/tc10-reference` are the ones the game ships. Regenerate them only with the scripts in its
  `src/` and compare: the three PNG files and `body.glb` come out byte for byte the same; `wheel.glb` differs by
  noise near 1e-35 and is compared numerically.
- Bundled cars are CC BY 4.0 and have a preview; `tools/validate.py --all --bundled` must pass.
- Generated binaries must not carry paths or names of the machine that made them (`templates/*/starter.blend`
  is saved through a neutral temporary folder for that reason).

## Loader (`godot/`)

- `PAINT_SHADER` in `godot/car_model.gd` decides every pixel of every car. Do not change its code without
  comparing screenshots in the game pixel by pixel. Even a harmless-looking rewrite matters: dividing by a uniform
  instead of a constant changed hundreds of pixels once.
- The loader must not assume where the module is mounted; it finds `cars/` and `classes/` relative to itself.
- Do not add a `project.godot` to this repository: Godot skips folders that contain one. Folders that Godot should
  not scan carry an empty `.gdignore`.
- Game-only things (ghost car, contact shadow, color palettes, race logic) stay in the game.

## Checks

    python3 tools/validate.py --all --bundled
    python3 -m unittest discover -s tests
