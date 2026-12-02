"""Tests of tools/validate.py. Bad packages are generated in a temporary folder; nothing is committed as a fixture."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))

import helpers as h  # noqa: E402
import validate as v  # noqa: E402

SCRIPT = h.ROOT / "tools" / "validate.py"


def errors(findings):
    return {f.code for f in findings if f.level == "error"}


def warnings(findings):
    return {f.code for f in findings if f.level == "warning"}


class PackageCase(unittest.TestCase):
    """Each test works on a fresh copy of the reference package."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)
        self.pkg = h.make_workspace(self.tmp)

    def check(self, **kw):
        return v.validate_package(self.pkg, **kw)

    def assertErrors(self, expected, findings=None):
        findings = self.check() if findings is None else findings
        self.assertEqual(set(expected), errors(findings), [f.message for f in findings])
        return findings

    def body(self, edit):
        h.patch_glb(self.pkg / "body.glb", edit)

    def wheel(self, edit):
        h.patch_glb(self.pkg / "wheel.glb", edit)

    def manifest(self, edit):
        h.patch_manifest(self.pkg, edit)

    def mesh_node(self, js, name):
        return next(n for n in js["nodes"] if n.get("name") == name)


class TestRepository(unittest.TestCase):
    def test_all_classes_valid(self):
        for f in sorted((h.ROOT / "classes").glob("*.json")):
            with self.subTest(cls=f.name):
                self.assertEqual([], v.validate_class(f))

    def test_all_packages_valid(self):
        packages = sorted(d for d in (h.ROOT / "cars").iterdir() if d.is_dir())
        self.assertTrue(packages)
        for d in packages:
            with self.subTest(package=d.name):
                found = v.validate_package(d, bundled=True)
                self.assertEqual([], [f for f in found if f.level == "error"], [f.message for f in found])

    def test_reference_has_no_warnings(self):
        self.assertEqual([], v.validate_package(h.REFERENCE, bundled=True))


class TestBodyTransform(PackageCase):
    def test_unapplied_scale(self):
        def edit(js, b):
            self.mesh_node(js, "Body")["scale"] = [0.01, 0.01, 0.01]
            h.map_positions(js, b, lambda p: [c * 100 for c in p], {"Body"})
        self.body(edit)
        found = self.assertErrors({"body-transform"})
        msg = next(f.message for f in found if f.code == "body-transform")
        self.assertIn("Body", msg)
        self.assertIn("Apply", msg)

    def test_parent_with_offset(self):
        def edit(js, b):
            off = [0.05, 0.02, -0.1]
            h.map_positions(js, b, lambda p: [p[0] - off[0], p[1] - off[1], p[2] - off[2]], {"Body"})
            js["nodes"].append({"name": "Rig", "translation": off, "children": [0]})
            js["scenes"][0]["nodes"] = [i for i in js["scenes"][0]["nodes"] if i != 0] + [len(js["nodes"]) - 1]
        self.body(edit)
        self.assertErrors({"body-transform"})


class TestRoles(PackageCase):
    def test_glass_renamed(self):
        self.body(lambda js, b: h.rename_material(js, "Glass", "Window"))
        self.assertErrors({"role-missing"})

    def test_paint_renamed(self):
        self.body(lambda js, b: h.rename_material(js, "Paint", "Lacquer"))
        self.assertErrors({"role-missing"})

    def test_tire_renamed(self):
        self.wheel(lambda js, b: h.rename_material(js, "Tire", "Rubber"))
        self.assertErrors({"role-missing"})

    def test_role_prefix_warning(self):
        self.body(lambda js, b: h.rename_material(js, "Anod", "PaintStripe"))
        found = self.check()
        self.assertEqual(set(), errors(found))
        self.assertEqual({"role-prefix"}, warnings(found))

    def test_blender_suffix_is_fine(self):
        self.body(lambda js, b: h.rename_material(js, "Paint", "Paint.001"))
        self.assertEqual([], self.check())


class TestPictures(PackageCase):
    def test_livery_size(self):
        h.write_png(self.pkg / "liveries" / "default.png", 1024, 1280)
        self.assertErrors({"livery-size"})

    def test_livery_rgb(self):
        h.write_png(self.pkg / "liveries" / "default.png", 2048, 2560, color_type=2)
        self.assertErrors({"png-format"})

    def test_numbers_size(self):
        h.write_png(self.pkg / "numbers.png", 2240, 224)
        self.assertErrors({"numbers-size"})

    def test_windows_size(self):
        h.write_png(self.pkg / "windows.png", 1024, 512, color_type=2)
        self.assertErrors({"windows-size"})

    def test_windows_rgb_is_fine(self):
        h.write_png(self.pkg / "windows.png", 2048, 1024, color_type=2)
        self.assertErrors(set())

    def test_preview_too_big(self):
        h.write_png(self.pkg / "preview.jpg", 100, 100)       # a PNG under a .jpg name
        self.assertErrors({"file-type"})
        self.manifest(lambda m: m.update(preview="preview.png"))
        h.write_png(self.pkg / "preview.png", 2000, 100)
        self.assertErrors({"preview"})


class TestFit(PackageCase):
    def shift(self, dx=0.0, dy=0.0, dz=0.0):
        self.body(lambda js, b: h.map_positions(js, b, lambda p: [p[0] + dx, p[1] + dy, p[2] + dz]))

    def test_forward(self):
        self.shift(dz=-0.006)
        self.assertErrors({"wheel-well"})

    def test_sideways(self):
        self.shift(dx=0.005)
        self.assertErrors({"not-centered"})

    def test_on_the_ground(self):
        self.shift(dy=0.033)
        found = self.check()
        got = errors(found)
        self.assertIn("shell-height", got)
        # The arches move up with the body and the wheels then cut into the lower shell wall: wheel-well is a
        # genuine consequence (SPEC 5.5.4), so it is allowed here besides the two codes of the brief.
        self.assertTrue(got <= {"shell-height", "envelope", "wheel-well"}, got)

    def test_leaves_envelope(self):
        self.shift(dy=0.05)
        self.assertIn("envelope", errors(self.check()))


class TestWheel(PackageCase):
    def scale_wheel(self, fx=1.0, fy=1.0, fz=1.0):
        self.wheel(lambda js, b: h.map_positions(js, b, lambda p: [p[0] * fx, p[1] * fy, p[2] * fz], {"Tire", "Rim"}))

    def test_radius(self):
        self.scale_wheel(fy=1.1, fz=1.1)
        self.assertErrors({"wheel-radius"})

    def test_width(self):
        self.scale_wheel(fx=1.3)
        self.assertErrors({"wheel-width"})

    def test_mirrored_face(self):
        def edit(js, b):
            h.map_positions(js, b, lambda p: [-p[0], p[1], p[2]])
            for n in js["nodes"]:
                if "translation" in n:
                    n["translation"][0] = -n["translation"][0]
        self.wheel(edit)
        found = self.check()
        self.assertEqual(set(), errors(found))
        self.assertEqual({"wheel-face"}, warnings(found))


class TestManifest(PackageCase):
    def test_missing_key(self):
        self.manifest(lambda m: m.pop("author"))
        self.assertErrors({"schema"})

    def test_misspelled_key(self):
        self.manifest(lambda m: m.update(autor=m.pop("author")))
        self.assertErrors({"schema"})

    def test_id_mismatch(self):
        self.manifest(lambda m: m.update(id="tc10-other"))
        self.assertErrors({"id-mismatch"})

    def test_unknown_class(self):
        self.manifest(lambda m: m.update({"class": "tc12"}))
        self.assertErrors({"class-unknown"})

    def test_file_missing(self):
        (self.pkg / "wheel.glb").unlink()
        self.assertErrors({"file-missing"})

    def test_dotdot_path(self):
        self.manifest(lambda m: m["models"].update(body="../tc10-reference/body.glb"))
        self.assertErrors({"schema"})

    def test_number_tile(self):
        self.manifest(lambda m: m["liveries"][0]["numbers"].update(side=[1900, 176]))
        self.assertErrors({"number-tile"})

    def test_number_tile_top(self):
        self.manifest(lambda m: m["liveries"][0]["numbers"].update(top=[956, 801]))
        self.assertErrors({"number-tile"})

    def test_duplicate_livery(self):
        self.manifest(lambda m: m["liveries"].append(dict(m["liveries"][0])))
        self.assertErrors({"livery-duplicate"})

    def test_bundled_needs_preview(self):
        self.manifest(lambda m: m.pop("preview"))
        self.assertErrors(set())
        self.assertErrors({"bundled"}, self.check(bundled=True))

    def test_bundled_license(self):
        self.manifest(lambda m: m.update(license="MIT"))
        self.assertErrors(set())
        self.assertErrors({"bundled"}, self.check(bundled=True))

    def test_json_syntax(self):
        (self.pkg / "car.json").write_text("{ not json", encoding="utf-8")
        self.assertErrors({"json-syntax"})

    def test_shell_center_warning(self):
        self.manifest(lambda m: m.update(shell_center=[0.0, 0.5, 3.0]))
        found = self.check()
        self.assertEqual(set(), errors(found))
        self.assertEqual({"shell-center"}, warnings(found))

    def test_extra_file(self):
        (self.pkg / "notes.txt").write_text("hello", encoding="utf-8")
        (self.pkg / "README.md").write_text("ignored", encoding="utf-8")
        (self.pkg / ".DS_Store").write_bytes(b"x")
        found = self.check()
        self.assertEqual(set(), errors(found))
        self.assertEqual({"extra-file"}, warnings(found))
        self.assertEqual(["notes.txt"], [f.file for f in found if f.code == "extra-file"])

    def test_classes_option(self):
        other = self.tmp / "elsewhere"
        other.mkdir()
        (self.tmp / "classes").rename(other / "classes")
        self.assertErrors({"class-unknown"})
        self.assertEqual(set(), errors(self.check(classes_dir=other / "classes")))


class TestModelFormat(PackageCase):
    def test_external_buffer(self):
        self.body(lambda js, b: js["buffers"][0].update(uri="body.bin"))
        self.assertErrors({"glb-external"})

    def test_animation(self):
        self.body(lambda js, b: js.update(animations=[{"channels": [], "samplers": []}]))
        self.assertErrors({"glb-feature"})

    def test_texture_images(self):
        self.body(lambda js, b: js.update(images=[{"bufferView": 0, "mimeType": "image/png"}]))
        self.assertErrors({"glb-feature"})

    def test_required_extension(self):
        self.wheel(lambda js, b: js.update(extensionsRequired=["KHR_draco_mesh_compression"]))
        self.assertErrors({"glb-feature"})

    def test_not_a_glb(self):
        (self.pkg / "wheel.glb").write_bytes(b"this is not a model at all, sorry")
        self.assertErrors({"glb-format"})

    def test_line_primitive(self):
        def edit(js, b):
            js["meshes"][js["nodes"][2]["mesh"]]["primitives"][0]["mode"] = 1
        self.body(edit)
        self.assertIn("glb-feature", errors(self.check()))

    def test_triangle_limit(self):
        with mock.patch.object(v, "MAX_BODY_TRIANGLES", 1000):
            self.assertErrors({"triangles"}, self.check())

    def test_normals_missing(self):
        def edit(js, b):
            for m in js["meshes"]:
                if m.get("name") == "Body":
                    for p in m["primitives"]:
                        p["attributes"].pop("NORMAL")
        self.body(edit)
        self.assertIn("normals-missing", errors(self.check()))

    def test_file_size(self):
        with mock.patch.object(v, "MAX_WHEEL_BYTES", 1000):
            self.assertErrors({"file-size"}, self.check())


class TestClass(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.dir = Path(self._tmp.name)
        self.data = json.loads((h.ROOT / "classes" / "tc10.json").read_text(encoding="utf-8"))

    def write(self, name="tc10.json"):
        path = self.dir / name
        path.write_text(json.dumps(self.data), encoding="utf-8")
        return path

    def test_envelope_wider_than_window(self):
        self.data["body_envelope"]["width"] = 0.25
        self.assertEqual({"class-envelope"}, errors(v.validate_class(self.write())))

    def test_envelope_longer_than_window(self):
        self.data["body_envelope"]["length"] = 0.5
        self.assertEqual({"class-envelope"}, errors(v.validate_class(self.write())))

    def test_id_mismatch(self):
        self.assertEqual({"id-mismatch"}, errors(v.validate_class(self.write("tc12.json"))))

    def test_schema(self):
        self.data["wheelbase"] = -1
        self.assertEqual({"schema"}, errors(v.validate_class(self.write())))


class TestSchemaChecker(unittest.TestCase):
    def test_repository_schemas_load(self):
        for name in ("car", "class"):
            self.assertIsInstance(v.load_schema(name), dict)

    def test_unsupported_keyword_raises(self):
        with self.assertRaises(v.SchemaError):
            v.verify_schema({"type": "object", "properties": {"a": {"type": "string", "enum": ["x"]}}})
        with self.assertRaises(v.SchemaError):
            v.verify_schema({"oneOf": []})
        with self.assertRaises(v.SchemaError):
            v.verify_schema({"$ref": "other.json"})

    def test_basic_rules(self):
        schema = {"type": "object", "required": ["a"], "additionalProperties": False,
                  "properties": {"a": {"type": "integer", "minimum": 1}, "b": {"const": True}}}
        v.verify_schema(schema)
        self.assertEqual([], v.check_schema({"a": 1, "b": True}, schema))
        self.assertEqual(1, len(v.check_schema({"a": 0}, schema)))
        self.assertEqual(1, len(v.check_schema({"a": True}, schema)))     # a bool is not an integer
        self.assertEqual(1, len(v.check_schema({"a": 1, "b": 1}, schema)))  # 1 is not true
        self.assertEqual(1, len(v.check_schema({"a": 1, "c": 1}, schema)))
        self.assertEqual("/c", v.check_schema({"a": 1, "c": 1}, schema)[0][0])
        self.assertEqual(1, len(v.check_schema({}, schema)))


class TestCommandLine(unittest.TestCase):
    def run_cli(self, *args):
        return subprocess.run([sys.executable, str(SCRIPT)] + list(args), capture_output=True, text=True, cwd=str(h.ROOT))

    def test_ok(self):
        r = self.run_cli("cars/tc10-reference")
        self.assertEqual(0, r.returncode, r.stdout + r.stderr)
        self.assertIn("OK cars/tc10-reference: 0 errors, 0 warnings", r.stdout)

    def test_errors_exit_1(self):
        with tempfile.TemporaryDirectory() as tmp:
            pkg = h.make_workspace(tmp)
            h.patch_manifest(pkg, lambda m: m.pop("author"))
            r = self.run_cli(str(pkg))
            self.assertEqual(1, r.returncode, r.stdout + r.stderr)
            self.assertIn("ERROR schema", r.stdout)
            self.assertIn("FAIL", r.stdout)

    def test_warnings_exit_0_and_quiet(self):
        with tempfile.TemporaryDirectory() as tmp:
            pkg = h.make_workspace(tmp)
            (pkg / "notes.txt").write_text("x", encoding="utf-8")
            r = self.run_cli(str(pkg))
            self.assertEqual(0, r.returncode)
            self.assertIn("WARN extra-file", r.stdout)
            r = self.run_cli("-q", str(pkg))
            self.assertEqual(0, r.returncode)
            self.assertNotIn("WARN", r.stdout)
            self.assertIn("1 warnings", r.stdout)

    def test_usage_errors_exit_2(self):
        self.assertEqual(2, self.run_cli().returncode)
        self.assertEqual(2, self.run_cli("no/such/folder").returncode)
        self.assertEqual(2, self.run_cli("--bogus").returncode)

    def test_json_output(self):
        r = self.run_cli("--json", "cars/tc10-reference")
        self.assertEqual(0, r.returncode)
        data = json.loads(r.stdout)
        self.assertEqual(0, data["errors"])
        self.assertTrue(data["results"][0]["ok"])

    def test_all_bundled(self):
        r = self.run_cli("--all", "--bundled")
        self.assertEqual(0, r.returncode, r.stdout + r.stderr)


if __name__ == "__main__":
    unittest.main()
