#!/usr/bin/env python3
"""Validator of the car package standard (SPEC.md, spec 1).

Checks class files (classes/<id>.json) and car packages (cars/<id>/). Python 3.9+, standard library only.

    python3 tools/validate.py cars/tc10-reference
    python3 tools/validate.py --all --bundled

Exit code: 0 = no errors (warnings allowed), 1 = at least one error, 2 = usage error.
The checks and their codes are listed in SPEC.md, Appendix B.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import re
import struct
import sys
from dataclasses import dataclass
from pathlib import Path

# ---------------------------------------------------------------------------------------------------------------
# Limits and tolerances (SPEC.md sections 5, 6 and 7). Everything the checks compare against is in this table.
# ---------------------------------------------------------------------------------------------------------------
KIB = 1024
MIB = 1024 * 1024
MAX_BODY_TRIANGLES = 80000
MAX_WHEEL_TRIANGLES = 4000
MAX_BODY_BYTES = 4 * MIB
MAX_WHEEL_BYTES = 512 * KIB
MAX_LIVERY_BYTES = 4 * MIB
MAX_NUMBERS_BYTES = 2 * MIB
MAX_WINDOWS_BYTES = 1 * MIB
MAX_PREVIEW_BYTES = 512 * KIB
MAX_PREVIEW_SIDE = 1920
MAX_TOTAL_BYTES = 32 * MIB
MAX_LIVERIES = 16                      # also enforced by the manifest schema

NUMBERS_SIZE = (2240, 672)             # 10 x 3 tiles of 224 x 224 (6.3)
WINDOWS_SIZE = (2048, 1024)            # laid out like the top region (6.4)
TILE = 224
SIDE_REGION = (2048, 512)              # region of the left or right side in the livery atlas (6.1)
TOP_REGION = (2048, 1024)

IDENTITY_TOL = 1e-6                    # accumulated transform of a painted mesh (5.4)
ENVELOPE_EPS = 1e-6                    # float32 noise allowance for the envelope (5.5)
CENTER_TOL = 0.002                     # painted shell centered: |xmin + xmax| at most this (5.5)
WELL_EPS = 1e-4                        # wheel wells (5.5)
SHELL_INSIDE_MIN_FRACTION = 0.01       # shell-center: share of painted vertices that must be "inside" (6.5)
SHELL_CENTER_Z_SCALE = 0.3             # the z factor of the inside test (6.5)

ROLES = ("Paint2", "Paint", "Glass", "Black", "Tire", "Rim", "Nut")
BODY_REQUIRED_ROLES = ("Paint", "Glass")
WHEEL_REQUIRED_ROLES = ("Tire", "Rim")
PAINTED_ROLES = ("Paint", "Glass")

IGNORED_NAMES = {"car.json", ".gdignore", ".DS_Store"}
IGNORED_SUFFIXES = (".import", ".uid")
IGNORED_PREFIXES = ("README", "LICENSE")

SAFE_PATH_RE = re.compile(r"^(?!.*\.\.)[A-Za-z0-9_][A-Za-z0-9_./-]*$")


# ---------------------------------------------------------------------------------------------------------------
# Findings
# ---------------------------------------------------------------------------------------------------------------
@dataclass(frozen=True)
class Finding:
    level: str      # "error" or "warning"
    code: str
    file: str       # path relative to the package folder (or the class file name)
    message: str

    def as_dict(self):
        return {"level": self.level, "code": self.code, "file": self.file, "message": self.message}


class Findings(list):
    def error(self, code, file, message):
        self._add("error", code, file, message)

    def warn(self, code, file, message):
        self._add("warning", code, file, message)

    def _add(self, level, code, file, message):
        f = Finding(level, code, file, message)
        if f not in self:
            self.append(f)


def mm(v):
    return "%.1f mm" % (v * 1000.0)


def fmt(v):
    return "%.4g" % v


# ---------------------------------------------------------------------------------------------------------------
# A small JSON Schema checker: exactly the keywords the two schemas of this repository use.
# ---------------------------------------------------------------------------------------------------------------
class SchemaError(Exception):
    """The schema itself uses something this checker does not implement."""


ANNOTATIONS = {"$schema", "$id", "title", "description"}
KEYWORDS = ANNOTATIONS | {
    "$defs", "$ref", "type", "properties", "required", "additionalProperties", "patternProperties", "items",
    "minItems", "maxItems", "const", "pattern", "minLength", "minimum", "maximum", "exclusiveMinimum",
}
TYPES = {"object", "string", "array", "number", "integer"}


def verify_schema(schema, where="#"):
    """Walk a schema and raise SchemaError at the first keyword that the checker does not implement."""
    if not isinstance(schema, dict):
        raise SchemaError("%s: a schema must be an object" % where)
    for key, value in schema.items():
        if key not in KEYWORDS:
            raise SchemaError("%s: unsupported schema keyword %r" % (where, key))
        if key == "type" and value not in TYPES:
            raise SchemaError("%s: unsupported type %r" % (where, value))
        if key == "$ref" and not (isinstance(value, str) and value.startswith("#/$defs/")):
            raise SchemaError("%s: unsupported $ref %r (only #/$defs/<name> is implemented)" % (where, value))
        if key == "additionalProperties" and value is not False:
            raise SchemaError("%s: only additionalProperties: false is implemented" % where)
        if key in ("properties", "patternProperties", "$defs"):
            for sub_key, sub in value.items():
                verify_schema(sub, "%s/%s/%s" % (where, key, sub_key))
        if key == "items":
            verify_schema(value, where + "/items")


def json_equal(a, b):
    if isinstance(a, bool) or isinstance(b, bool):
        return isinstance(a, bool) and isinstance(b, bool) and a == b
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return a == b
    if isinstance(a, list) and isinstance(b, list):
        return len(a) == len(b) and all(json_equal(x, y) for x, y in zip(a, b))
    if isinstance(a, dict) and isinstance(b, dict):
        return a.keys() == b.keys() and all(json_equal(a[k], b[k]) for k in a)
    return type(a) == type(b) and a == b


def json_type_ok(value, name):
    if name == "object":
        return isinstance(value, dict)
    if name == "array":
        return isinstance(value, list)
    if name == "string":
        return isinstance(value, str)
    if name == "number":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    if name == "integer":
        return (isinstance(value, int) and not isinstance(value, bool)) or (isinstance(value, float) and value.is_integer())
    return False


def pointer(parts):
    return "/" + "/".join(str(p).replace("~", "~0").replace("/", "~1") for p in parts) if parts else "/"


def describe(value):
    text = json.dumps(value, ensure_ascii=False)
    return text if len(text) <= 60 else text[:57] + "..."


def check_schema(instance, schema, root=None, path=()):
    """Return a list of (json pointer, message) for every place where instance breaks schema."""
    root = root if root is not None else schema
    out = []
    note = schema.get("description")
    hint = (" Rule: %s" % note) if note else ""
    if "$ref" in schema:
        target = root
        for part in schema["$ref"][2:].split("/"):
            if not isinstance(target, dict) or part not in target:
                raise SchemaError("unresolved $ref %r" % schema["$ref"])
            target = target[part]
        out += check_schema(instance, target, root, path)
    if "type" in schema and not json_type_ok(instance, schema["type"]):
        out.append((pointer(path), "must be of type %s but is %s.%s" % (schema["type"], describe(instance), hint)))
        return out
    if "const" in schema and not json_equal(instance, schema["const"]):
        out.append((pointer(path), "must be exactly %s but is %s.%s" % (describe(schema["const"]), describe(instance), hint)))
    if isinstance(instance, str):
        if "minLength" in schema and len(instance) < schema["minLength"]:
            out.append((pointer(path), "must have at least %d characters but is %s.%s" % (schema["minLength"], describe(instance), hint)))
        if "pattern" in schema and not re.search(schema["pattern"], instance):
            extra = " It must not contain '..'." if ".." in instance else ""
            out.append((pointer(path), "%s is not an allowed value (pattern %s).%s%s" % (describe(instance), schema["pattern"], extra, hint)))
    if isinstance(instance, (int, float)) and not isinstance(instance, bool):
        if "minimum" in schema and instance < schema["minimum"]:
            out.append((pointer(path), "must be at least %s but is %s." % (fmt(schema["minimum"]), fmt(instance))))
        if "maximum" in schema and instance > schema["maximum"]:
            out.append((pointer(path), "must be at most %s but is %s." % (fmt(schema["maximum"]), fmt(instance))))
        if "exclusiveMinimum" in schema and instance <= schema["exclusiveMinimum"]:
            out.append((pointer(path), "must be greater than %s but is %s." % (fmt(schema["exclusiveMinimum"]), fmt(instance))))
    if isinstance(instance, list):
        if "minItems" in schema and len(instance) < schema["minItems"]:
            out.append((pointer(path), "must have at least %d items but has %d.%s" % (schema["minItems"], len(instance), hint)))
        if "maxItems" in schema and len(instance) > schema["maxItems"]:
            out.append((pointer(path), "must have at most %d items but has %d.%s" % (schema["maxItems"], len(instance), hint)))
        if "items" in schema:
            for i, item in enumerate(instance):
                out += check_schema(item, schema["items"], root, path + (i,))
    if isinstance(instance, dict):
        props = schema.get("properties", {})
        pats = schema.get("patternProperties", {})
        for key in schema.get("required", []):
            if key not in instance:
                out.append((pointer(path), "the required key %r is missing." % key))
        for key, value in instance.items():
            matched = False
            if key in props:
                matched = True
                out += check_schema(value, props[key], root, path + (key,))
            for pat, sub in pats.items():
                if re.search(pat, key):
                    matched = True
                    out += check_schema(value, sub, root, path + (key,))
            if not matched and schema.get("additionalProperties") is False:
                out.append((pointer(path + (key,)), "unknown key %r (check the spelling; keys starting with 'x-' are free for private use where allowed)." % key))
    return out


_schema_cache = {}


def load_schema(name):
    """Load and verify schema/<name>.schema.json of the repository this script lives in."""
    if name not in _schema_cache:
        path = Path(__file__).resolve().parent.parent / "schema" / ("%s.schema.json" % name)
        with open(path, "r", encoding="utf-8") as f:
            schema = json.load(f)
        verify_schema(schema)
        _schema_cache[name] = schema
    return _schema_cache[name]


def read_json(path, relname, findings):
    """Read a JSON file; on failure add a json-syntax finding and return None."""
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except UnicodeDecodeError:
        findings.error("json-syntax", relname, "%s is not UTF-8 text. Save the file as UTF-8." % relname)
    except json.JSONDecodeError as e:
        findings.error("json-syntax", relname, "%s is not valid JSON: %s (line %d, column %d). Fix the syntax; a missing or extra comma is the usual cause." % (relname, e.msg, e.lineno, e.colno))
    except OSError as e:
        findings.error("file-missing", relname, "%s cannot be read: %s." % (relname, e.strerror))
    return None


# ---------------------------------------------------------------------------------------------------------------
# Class files
# ---------------------------------------------------------------------------------------------------------------
def validate_class(path):
    """Check one class file. Returns a list of Finding."""
    path = Path(path)
    name = path.name
    findings = Findings()
    data = read_json(path, name, findings)
    if data is None:
        return list(findings)
    for ptr, msg in check_schema(data, load_schema("class")):
        findings.error("schema", name, "%s: %s" % (ptr, msg))
    if not isinstance(data, dict):
        return list(findings)
    cid = data.get("id")
    if isinstance(cid, str) and cid != path.stem:
        findings.error("id-mismatch", name, "The id \"%s\" differs from the file name \"%s\". Rename the file to %s.json or change the id." % (cid, path.stem, cid))
    env, box = data.get("body_envelope"), data.get("livery_box")
    try:
        e_lo, e_hi = -env["front"], env["length"] - env["front"]
        b_lo, b_hi = -box["front"], box["length"] - box["front"]
        e_half, b_half = env["width"] / 2.0, box["width"] / 2.0
    except (TypeError, KeyError):
        return list(findings)
    problems = []
    if e_lo < b_lo - 1e-9 or e_hi > b_hi + 1e-9:
        problems.append("the envelope spans z from %s to %s m but the livery window only from %s to %s m" % (fmt(e_lo), fmt(e_hi), fmt(b_lo), fmt(b_hi)))
    if e_half > b_half + 1e-9:
        problems.append("the envelope is %s m wide but the livery window only %s m" % (fmt(env["width"]), fmt(box["width"])))
    if problems:
        findings.error("class-envelope", name, "The body envelope does not fit the livery window: %s. Parts of a body outside the window could not be painted; make the window larger or the envelope smaller." % "; ".join(problems))
    return list(findings)


# ---------------------------------------------------------------------------------------------------------------
# Pictures: PNG header, JPEG header
# ---------------------------------------------------------------------------------------------------------------
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
PNG_COLOR_NAMES = {0: "grayscale", 2: "RGB", 3: "palette", 4: "grayscale with alpha", 6: "RGBA"}


def read_png_header(data):
    """Return (width, height, bit depth, color type) or None when the file is not a PNG with an IHDR chunk."""
    if len(data) < 33 or data[:8] != PNG_SIGNATURE or data[12:16] != b"IHDR":
        return None
    width, height, depth, ctype = struct.unpack(">IIBB", data[16:26])
    return width, height, depth, ctype


def read_jpeg_size(data):
    """Return (width, height) from the first start-of-frame marker, or None."""
    if data[:2] != b"\xff\xd8":
        return None
    i, n = 2, len(data)
    while i + 4 <= n:
        if data[i] != 0xFF:
            i += 1
            continue
        marker = data[i + 1]
        if marker == 0xFF:
            i += 1
            continue
        if marker == 0x01 or 0xD0 <= marker <= 0xD8 or marker == 0x00:
            i += 2
            continue
        if marker == 0xD9:
            return None
        length = struct.unpack(">H", data[i + 2:i + 4])[0]
        if 0xC0 <= marker <= 0xCF and marker not in (0xC4, 0xC8, 0xCC):
            if i + 9 > n:
                return None
            height, width = struct.unpack(">HH", data[i + 5:i + 9])
            return width, height
        i += 2 + length
    return None


# ---------------------------------------------------------------------------------------------------------------
# glTF binary reading
# ---------------------------------------------------------------------------------------------------------------
IDENTITY = (1.0, 0.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 0.0, 1.0)  # column-major
COMPONENT_FORMATS = {5120: "b", 5121: "B", 5122: "h", 5123: "H", 5125: "I", 5126: "f"}
TYPE_COUNTS = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4, "MAT2": 4, "MAT3": 9, "MAT4": 16}


class GlbError(Exception):
    pass


def parse_glb(data):
    """Split a .glb into (json dict, binary chunk or None). Raise GlbError when the container is broken."""
    if len(data) < 20:
        raise GlbError("the file is too short to be a glTF binary file")
    magic, version, length = struct.unpack_from("<4sII", data, 0)
    if magic != b"glTF":
        raise GlbError("the file does not start with the glTF binary header")
    if version != 2:
        raise GlbError("the container version is %d, spec 1 needs glTF 2.0" % version)
    if length > len(data):
        raise GlbError("the header says %d bytes but the file has only %d (truncated file)" % (length, len(data)))
    js = None
    binary = None
    off = 12
    while off + 8 <= length:
        n, kind = struct.unpack_from("<II", data, off)
        chunk = data[off + 8:off + 8 + n]
        if len(chunk) < n:
            raise GlbError("a chunk runs past the end of the file")
        if kind == 0x4E4F534A and js is None:
            try:
                js = json.loads(chunk.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError) as e:
                raise GlbError("the JSON chunk cannot be parsed: %s" % e)
        elif kind == 0x004E4942 and binary is None:
            binary = chunk
        off += 8 + n
    if not isinstance(js, dict):
        raise GlbError("the file has no JSON chunk")
    if js.get("asset", {}).get("version") != "2.0":
        raise GlbError("asset.version is not \"2.0\"")
    return js, binary


def mat_mul(a, b):
    out = [0.0] * 16
    for c in range(4):
        for r in range(4):
            out[c * 4 + r] = sum(a[k * 4 + r] * b[c * 4 + k] for k in range(4))
    return tuple(out)


def local_matrix(node):
    if "matrix" in node:
        m = node["matrix"]
        if len(m) != 16:
            raise GlbError("a node matrix does not have 16 numbers")
        return tuple(float(v) for v in m)
    tx, ty, tz = node.get("translation", (0.0, 0.0, 0.0))
    qx, qy, qz, qw = node.get("rotation", (0.0, 0.0, 0.0, 1.0))
    sx, sy, sz = node.get("scale", (1.0, 1.0, 1.0))
    n = math.sqrt(qx * qx + qy * qy + qz * qz + qw * qw) or 1.0
    qx, qy, qz, qw = qx / n, qy / n, qz / n, qw / n
    r00 = 1 - 2 * (qy * qy + qz * qz)
    r01 = 2 * (qx * qy - qz * qw)
    r02 = 2 * (qx * qz + qy * qw)
    r10 = 2 * (qx * qy + qz * qw)
    r11 = 1 - 2 * (qx * qx + qz * qz)
    r12 = 2 * (qy * qz - qx * qw)
    r20 = 2 * (qx * qz - qy * qw)
    r21 = 2 * (qy * qz + qx * qw)
    r22 = 1 - 2 * (qx * qx + qy * qy)
    return (r00 * sx, r10 * sx, r20 * sx, 0.0,
            r01 * sy, r11 * sy, r21 * sy, 0.0,
            r02 * sz, r12 * sz, r22 * sz, 0.0,
            float(tx), float(ty), float(tz), 1.0)


def is_identity(m, tol=IDENTITY_TOL):
    return all(abs(a - b) <= tol for a, b in zip(m, IDENTITY))


def describe_transform(m):
    """Scale, rotation and offset of a matrix as text for an error message."""
    sx = math.sqrt(m[0] ** 2 + m[1] ** 2 + m[2] ** 2)
    sy = math.sqrt(m[4] ** 2 + m[5] ** 2 + m[6] ** 2)
    sz = math.sqrt(m[8] ** 2 + m[9] ** 2 + m[10] ** 2)
    angle = 0.0
    if sx > 1e-12 and sy > 1e-12 and sz > 1e-12:
        trace = m[0] / sx + m[5] / sy + m[10] / sz
        angle = math.degrees(math.acos(max(-1.0, min(1.0, (trace - 1.0) / 2.0))))
    return "scale (%s, %s, %s), rotation %.2f degrees, offset (%s, %s, %s) m" % (
        fmt(sx), fmt(sy), fmt(sz), angle, fmt(m[12]), fmt(m[13]), fmt(m[14]))


def role_of(name):
    """Role of a material by the longest role name it starts with (SPEC 5.2), or None."""
    best = None
    if isinstance(name, str):
        for role in ROLES:
            if name.startswith(role) and (best is None or len(role) > len(best)):
                best = role
    return best


ROLE_SUFFIX_RE = re.compile(r"^\.\d+$")


class Prim:
    __slots__ = ("role", "material", "node", "xs", "ys", "zs", "normals", "tris")


class Model:
    def __init__(self):
        self.prims = []
        self.triangles = 0
        self.roles = set()
        self.material_names = []

    def of(self, *roles):
        return [p for p in self.prims if p.role in roles]


def accessor_floats(js, binary, index, what):
    """Read a float accessor as a flat tuple of floats. Raise GlbError on any inconsistency."""
    acc = js["accessors"][index]
    if "bufferView" not in acc:
        raise GlbError("%s has no bufferView" % what)
    view = js["bufferViews"][acc["bufferView"]]
    ncomp = TYPE_COUNTS[acc["type"]]
    count = acc["count"]
    stride = view.get("byteStride", 4 * ncomp)
    off = view.get("byteOffset", 0) + acc.get("byteOffset", 0)
    if count and off + (count - 1) * stride + 4 * ncomp > len(binary):
        raise GlbError("%s reads past the end of the binary chunk" % what)
    if stride == 4 * ncomp:
        return struct.unpack_from("<%df" % (count * ncomp), binary, off)
    out = []
    unpack = struct.Struct("<%df" % ncomp).unpack_from
    for i in range(count):
        out.extend(unpack(binary, off + i * stride))
    return tuple(out)


def accessor_count_of_indices(js, binary, index):
    """Number of indices of an index accessor, validated against the binary chunk."""
    acc = js["accessors"][index]
    fmt_char = COMPONENT_FORMATS.get(acc["componentType"])
    if fmt_char is None or acc["type"] != "SCALAR":
        raise GlbError("an index accessor is not a scalar of integers")
    view = js["bufferViews"][acc["bufferView"]]
    size = struct.calcsize(fmt_char)
    off = view.get("byteOffset", 0) + acc.get("byteOffset", 0)
    if acc["count"] and off + acc["count"] * size > len(binary):
        raise GlbError("an index accessor reads past the end of the binary chunk")
    return acc["count"]


def load_model(path, relname, kind, findings):
    """Read a model file and run the format checks. Returns a Model (possibly incomplete) or None."""
    try:
        data = Path(path).read_bytes()
    except OSError as e:
        findings.error("file-missing", relname, "%s cannot be read: %s." % (relname, e.strerror))
        return None
    try:
        js, binary = parse_glb(data)
    except GlbError as e:
        findings.error("glb-format", relname, "%s is not a readable glTF 2.0 binary file: %s. Export the model again as glTF Binary (.glb) from your modeling program." % (relname, e))
        return None
    try:
        return analyze_glb(js, binary, relname, kind, findings)
    except (GlbError, KeyError, IndexError, TypeError, ValueError, struct.error, AttributeError) as e:
        findings.error("glb-format", relname, "%s is not a consistent glTF 2.0 file (%s: %s). Export the model again from your modeling program." % (relname, type(e).__name__, e))
        return None


def analyze_glb(js, binary, relname, kind, findings):
    model = Model()
    limit = MAX_BODY_TRIANGLES if kind == "body" else MAX_WHEEL_TRIANGLES

    # --- external data and forbidden features (5.1)
    buffers = js.get("buffers", [])
    for b in buffers:
        if "uri" in b:
            findings.error("glb-external", relname, "%s has a buffer that refers to external data (uri). Spec 1 needs everything inside the .glb file: export as glTF Binary, not glTF Separate or Embedded." % relname)
            break
    if len(buffers) != 1:
        findings.error("glb-format", relname, "%s has %d buffers; spec 1 needs exactly one, stored in the binary chunk of the file." % (relname, len(buffers)))
    if binary is None:
        if js.get("accessors"):
            findings.error("glb-format", relname, "%s has no binary chunk although it has accessors." % relname)
            return model
        binary = b""
    features = []
    for key, label in (("images", "images"), ("textures", "textures"), ("samplers", "samplers"), ("animations", "animations"),
                       ("skins", "skins"), ("cameras", "cameras")):
        if js.get(key):
            features.append(label)
    if js.get("extensionsRequired"):
        features.append("required extensions (%s)" % ", ".join(map(str, js["extensionsRequired"])))
    bad_ext = [e for e in js.get("extensionsUsed", []) if not str(e).startswith("KHR_materials_")]
    if bad_ext:
        features.append("extensions (%s); only KHR_materials_* is allowed" % ", ".join(map(str, bad_ext)))
    if any("sparse" in a for a in js.get("accessors", [])):
        features.append("sparse accessors")

    materials = js.get("materials", [])
    model.material_names = [m.get("name") for m in materials]

    # --- role by material name, with the prefix warning (5.2)
    for name in sorted({n for n in model.material_names if isinstance(n, str)}):
        role = role_of(name)
        if role and name != role and not (name.startswith(role) and ROLE_SUFFIX_RE.match(name[len(role):])):
            findings.warn("role-prefix", relname, "The material \"%s\" starts with the role name %s and is therefore treated as %s. If that is not what you want, rename it so that it does not start with a role name (Paint, Paint2, Glass, Black, Tire, Rim, Nut); Blender's suffixes such as \"%s.001\" are fine." % (name, role, role, role))

    # --- primitive data, read once
    cache = {}

    def primitive(mi, pi):
        key = (mi, pi)
        if key in cache:
            return cache[key]
        pr = js["meshes"][mi]["primitives"][pi]
        mat_index = pr.get("material")
        mname = model.material_names[mat_index] if mat_index is not None and mat_index < len(model.material_names) else None
        role = role_of(mname)
        if pr.get("mode", 4) != 4:
            features.append("a primitive mode other than triangles (mode %s)" % pr.get("mode"))
            cache[key] = None
            return None
        if pr.get("targets"):
            features.append("morph targets")
        attrs = pr.get("attributes", {})
        if "POSITION" not in attrs:
            raise GlbError("a primitive has no POSITION attribute")
        pacc = js["accessors"][attrs["POSITION"]]
        if pacc.get("componentType") != 5126 or pacc.get("type") != "VEC3":
            features.append("POSITION that is not float VEC3")
            cache[key] = None
            return None
        flat = accessor_floats(js, binary, attrs["POSITION"], "POSITION")
        normals = None
        if "NORMAL" in attrs:
            nacc = js["accessors"][attrs["NORMAL"]]
            if nacc.get("componentType") == 5126 and nacc.get("type") == "VEC3":
                normals = accessor_floats(js, binary, attrs["NORMAL"], "NORMAL")
        if "indices" in pr:
            tris = accessor_count_of_indices(js, binary, pr["indices"]) // 3
        else:
            tris = len(flat) // 9
        result = (role, flat, normals, tris, mname)
        cache[key] = result
        return result

    # --- scene graph with accumulated transforms
    nodes = js.get("nodes", [])
    scenes = js.get("scenes", [])
    if scenes:
        roots = scenes[js.get("scene", 0)].get("nodes", [])
    else:
        children = {c for n in nodes for c in n.get("children", [])}
        roots = [i for i in range(len(nodes)) if i not in children]
    stack = [(r, IDENTITY, ()) for r in reversed(roots)]
    transform_reported = set()
    no_normals_reported = set()
    while stack:
        idx, parent, path = stack.pop()
        if idx in path:
            raise GlbError("the node hierarchy has a cycle")
        node = nodes[idx]
        local = local_matrix(node)
        world = mat_mul(parent, local) if not is_identity(local, 0.0) else parent
        chain = path + (idx,)
        for child in reversed(node.get("children", [])):
            stack.append((child, world, chain))
        if "camera" in node and "cameras" not in features:
            features.append("cameras")
        if "skin" in node and "skins" not in features:
            features.append("skins")
        if "mesh" not in node:
            continue
        mi = node["mesh"]
        mesh = js["meshes"][mi]
        if mesh.get("weights"):
            features.append("morph targets")
        node_name = node.get("name", "node %d" % idx)
        identity = is_identity(world)
        for pi in range(len(mesh["primitives"])):
            got = primitive(mi, pi)
            if got is None:
                continue
            role, flat, normals, tris, mname = got
            model.triangles += tris
            p = Prim()
            p.role, p.material, p.node, p.tris = role, mname, node_name, tris
            if identity:
                p.xs, p.ys, p.zs = flat[0::3], flat[1::3], flat[2::3]
            else:
                x0, y0, z0 = flat[0::3], flat[1::3], flat[2::3]
                m = world
                p.xs = [m[0] * x + m[4] * y + m[8] * z + m[12] for x, y, z in zip(x0, y0, z0)]
                p.ys = [m[1] * x + m[5] * y + m[9] * z + m[13] for x, y, z in zip(x0, y0, z0)]
                p.zs = [m[2] * x + m[6] * y + m[10] * z + m[14] for x, y, z in zip(x0, y0, z0)]
            p.normals = normals
            model.prims.append(p)
            if role:
                model.roles.add(role)
            if role in PAINTED_ROLES:
                if kind == "body" and not identity and idx not in transform_reported:
                    transform_reported.add(idx)
                    sources = [nodes[n].get("name", "node %d" % n) for n in chain if not is_identity(local_matrix(nodes[n]), 0.0)]
                    findings.error("body-transform", relname, "The node \"%s\" carries a Paint or Glass mesh but its accumulated transform is not the identity: %s (set on: %s). The livery and the inside test use the vertices stored in the mesh, so the paint would land in the wrong place. In Blender apply all transforms (Object > Apply > All Transforms) and export again; make sure the parent objects have no transform either." % (node_name, describe_transform(world), ", ".join('"%s"' % s for s in sources) or "unknown"))
                if normals is None and (mi, pi) not in no_normals_reported:
                    no_normals_reported.add((mi, pi))
                    findings.error("normals-missing", relname, "A %s primitive of the mesh on node \"%s\" has no normals. Export with normals enabled (Blender: Geometry > Normals) or add them." % (role, node_name))
    if features:
        seen = []
        for f in features:
            if f not in seen:
                seen.append(f)
        findings.error("glb-feature", relname, "%s uses something spec 1 does not allow: %s. Remove it before exporting (textures are not used; colors and factors only) and use plain triangle meshes with float positions." % (relname, "; ".join(seen)))

    if model.triangles > limit:
        findings.error("triangles", relname, "%s has %d triangles, the limit is %d. Reduce the mesh (Blender: Decimate modifier, or fewer subdivisions)." % (relname, model.triangles, limit))
    required = BODY_REQUIRED_ROLES if kind == "body" else WHEEL_REQUIRED_ROLES
    for role in required:
        if role not in model.roles:
            names = [n for n in model.material_names if n]
            findings.error("role-missing", relname, "%s has no surface with the material role %s. Name the material of that part %s (or start its name with it; Blender's suffix .001 is fine). Material names found in the file: %s." % (relname, role, role, ", ".join('"%s"' % n for n in names) or "none"))
    return model


# ---------------------------------------------------------------------------------------------------------------
# Geometric checks
# ---------------------------------------------------------------------------------------------------------------
def bounds(prims):
    """(xmin, xmax, ymin, ymax, zmin, zmax) over the vertices of the primitives, or None."""
    prims = [p for p in prims if len(p.xs)]
    if not prims:
        return None
    return (min(min(p.xs) for p in prims), max(max(p.xs) for p in prims),
            min(min(p.ys) for p in prims), max(max(p.ys) for p in prims),
            min(min(p.zs) for p in prims), max(max(p.zs) for p in prims))


def check_body_fit(model, cls, relname, findings):
    env = cls["body_envelope"]
    G = cls["ground"]
    allb = bounds(model.prims)
    if allb:
        xmin, xmax, ymin, ymax, zmin, zmax = allb
        lim = {"x": (-env["width"] / 2.0, env["width"] / 2.0),
               "y": (G + env["clearance"], G + env["height"]),
               "z": (-env["front"], env["length"] - env["front"])}
        found = {"x": (xmin, xmax), "y": (ymin, ymax), "z": (zmin, zmax)}
        problems = []
        for axis in "xyz":
            lo, hi = found[axis]
            if lo < lim[axis][0] - ENVELOPE_EPS:
                problems.append("%s starts at %s m, %s below the allowed %s m" % (axis, fmt(lo), mm(lim[axis][0] - lo), fmt(lim[axis][0])))
            if hi > lim[axis][1] + ENVELOPE_EPS:
                problems.append("%s reaches %s m, %s above the allowed %s m" % (axis, fmt(hi), mm(hi - lim[axis][1]), fmt(lim[axis][1])))
        if problems:
            findings.error("envelope", relname, "The body leaves the envelope of class %s: %s. Scale or move the model so that every part stays inside the box (front axle center at the origin, +Y up, -Z forward, the ground at y = %s m)." % (cls["id"], "; ".join(problems), fmt(G)))
    if any(r not in model.roles for r in BODY_REQUIRED_ROLES):
        return          # role-missing is already reported; the checks below need both surfaces
    shell = model.of(*PAINTED_ROLES)
    sb = bounds(shell)
    if not sb:
        return
    xmin, xmax, ymin, ymax, zmin, zmax = sb
    top = G + env["shell_bottom_max"]
    if ymin > top + ENVELOPE_EPS:
        findings.error("shell-height", relname, "The lowest point of the painted shell (Paint and Glass) is at y = %s m, %s above the ground; the class allows at most %s above the ground (y <= %s m). The origin of the body is probably on the ground instead of at wheel-center height: put the front axle center at the origin, so that the ground is at y = %s m." % (fmt(ymin), mm(ymin - G), mm(env["shell_bottom_max"]), fmt(top), fmt(G)))
    if abs(xmin + xmax) > CENTER_TOL:
        findings.error("not-centered", relname, "The painted shell spans x from %s to %s m, so its middle is %s off the center line; at most %s is allowed. Move the body sideways until it is symmetric about x = 0 (in Blender, X is the same left-right axis)." % (fmt(xmin), fmt(xmax), mm(abs(xmin + xmax) / 2.0), mm(CENTER_TOL / 2.0)))
    # wheel wells
    radius = cls["wheel_radius"] - WELL_EPS
    half_w = cls["wheel_width"] / 2.0 - WELL_EPS
    ht = cls["half_track"]
    wb = cls["wheelbase"]
    hits = 0
    worst = (0.0, None)
    for p in shell:
        for x, y, z in zip(p.xs, p.ys, p.zs):
            if abs(abs(x) - ht) >= half_w:
                continue
            for az in (0.0, wb):
                d = math.hypot(y, z - az)
                if d < radius:
                    hits += 1
                    depth = radius - d
                    if depth > worst[0]:
                        worst = (depth, (x, y, z))
    if hits:
        findings.error("wheel-well", relname, "%d vertices of the painted shell lie inside a wheel; the deepest is %s inside the tire at (%s, %s, %s) m. The wheel arches must sit over the wheels: the front axle center is the origin, the rear axle is at z = %s m, wheels at x = +-%s m. A body shifted along or across the car fails here; check where the origin of the model is." % (hits, mm(worst[0]), fmt(worst[1][0]), fmt(worst[1][1]), fmt(worst[1][2]), fmt(wb), fmt(ht)))


def check_shell_center(model, shell_center, relname, findings):
    if any(r not in model.roles for r in BODY_REQUIRED_ROLES):
        return
    shell = model.of(*PAINTED_ROLES)
    sb = bounds(shell)
    if not sb or not (isinstance(shell_center, list) and len(shell_center) == 3
                      and all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in shell_center)):
        return
    cx, cy, cz = shell_center
    xmin, xmax, ymin, ymax, zmin, zmax = sb
    if not (xmin <= cx <= xmax and ymin <= cy <= ymax and zmin <= cz <= zmax):
        findings.warn("shell-center", "car.json", "shell_center (%s, %s, %s) lies outside the bounding box of the painted shell (x %s..%s, y %s..%s, z %s..%s m). Pick a point on the center line, about halfway along the cabin and near the floor of the shell, so that the inner faces of the shell point to it." % (fmt(cx), fmt(cy), fmt(cz), fmt(xmin), fmt(xmax), fmt(ymin), fmt(ymax), fmt(zmin), fmt(zmax)))
        return
    total = inside = 0
    for p in shell:
        if p.normals is None:
            continue
        nx, ny, nz = p.normals[0::3], p.normals[1::3], p.normals[2::3]
        total += len(p.xs)
        for x, y, z, a, b, c in zip(p.xs, p.ys, p.zs, nx, ny, nz):
            if a * (x - cx) + b * (y - cy) + SHELL_CENTER_Z_SCALE * c * (z - cz) < 0.0:
                inside += 1
    if total and inside < SHELL_INSIDE_MIN_FRACTION * total:
        findings.warn("shell-center", "car.json", "Only %d of %d painted vertices (%.2f %%) face the shell_center (%s, %s, %s), less than %.0f %%. The shell seems to have no inner faces, or shell_center is in the wrong place. Give the shell a thickness (Blender: Solidify modifier) so the inside is dark through the windows; a single sheet works but shows the livery on both sides." % (inside, total, 100.0 * inside / total, fmt(cx), fmt(cy), fmt(cz), 100.0 * SHELL_INSIDE_MIN_FRACTION))


def check_wheel(model, cls, relname, findings):
    allb = bounds(model.prims)
    if not allb:
        return
    xmin, xmax, ymin, ymax, zmin, zmax = allb
    tol_r = cls["wheel_tolerance"]["radius"]
    tol_w = cls["wheel_tolerance"]["width"]
    R = cls["wheel_radius"]
    W = cls["wheel_width"]
    rmax = 0.0
    for p in model.prims:
        for y, z in zip(p.ys, p.zs):
            d = y * y + z * z
            if d > rmax:
                rmax = d
    rmax = math.sqrt(rmax)
    problems = []
    if abs(rmax - R) > tol_r:
        problems.append("the largest distance from the X axis is %s m (radius), expected %s m +- %s" % (fmt(rmax), fmt(R), mm(tol_r)))
    for axis, lo, hi in (("y", ymin, ymax), ("z", zmin, zmax)):
        if abs(hi - rmax) > tol_r or abs(lo + rmax) > tol_r:
            problems.append("the wheel spans %s from %s to %s m but should be centered on the axle line (+-%s m, within %s)" % (axis, fmt(lo), fmt(hi), fmt(rmax), mm(tol_r)))
    if problems:
        findings.error("wheel-radius", relname, "The wheel has a wrong radius or is not centered on its axis: %s. Model the wheel around the X axis with the origin at its center, and size it to a diameter of %s." % ("; ".join(problems), mm(2 * R)))
    width = xmax - xmin
    wproblems = []
    if abs(width - W) > tol_w:
        wproblems.append("the wheel is %s m wide (x from %s to %s), expected %s m +- %s" % (fmt(width), fmt(xmin), fmt(xmax), fmt(W), mm(tol_w)))
    if abs(xmin + xmax) > tol_w:
        wproblems.append("the wheel is not centered across: x from %s to %s m, so its middle is %s from the origin (at most %s)" % (fmt(xmin), fmt(xmax), mm(abs(xmin + xmax) / 2.0), mm(tol_w)))
    if wproblems:
        findings.error("wheel-width", relname, "The wheel has a wrong width or is not centered across: %s. The wheel axis is X and the origin is in the middle of the wheel." % "; ".join(wproblems))
    rim = model.of("Rim")
    count = sum(len(p.xs) for p in rim)
    if count:
        mean_x = sum(sum(p.xs) for p in rim) / count
        if mean_x > 0:
            findings.warn("wheel-face", relname, "The mean x of the Rim vertices is %s m, positive: the disc seems to face +X. The outer face of the wheel (the visible side of the disc) must point to -X; the game turns the wheel by 180 degrees for the right side." % fmt(mean_x))


# ---------------------------------------------------------------------------------------------------------------
# Package
# ---------------------------------------------------------------------------------------------------------------
def find_class(pkg, class_id, classes_dir):
    if classes_dir is not None:
        candidates = [Path(classes_dir)]
    else:
        pkg = Path(os.path.abspath(pkg))
        candidates = [pkg.parent.parent / "classes", pkg.parent / "classes"]
    for d in candidates:
        f = d / ("%s.json" % class_id)
        if f.is_file():
            return f
    return None


def safe_rel(value, suffixes):
    """The path of a manifest value when it is a safe relative path with a wanted extension, else None."""
    if isinstance(value, str) and SAFE_PATH_RE.match(value) and value.lower().endswith(suffixes):
        return value
    return None


def dig(data, *keys):
    for k in keys:
        if isinstance(data, dict) and k in data:
            data = data[k]
        elif isinstance(data, list) and isinstance(k, int) and 0 <= k < len(data):
            data = data[k]
        else:
            return None
    return data


def validate_package(path, classes_dir=None, bundled=False):
    """Check one car package folder. Returns a list of Finding (file paths are relative to the package)."""
    pkg = Path(path)
    findings = Findings()
    manifest_path = pkg / "car.json"
    if not manifest_path.is_file():
        findings.error("file-missing", "car.json", "The package has no car.json. Every package needs a manifest named car.json (SPEC 4.1).")
        return list(findings)
    manifest = read_json(manifest_path, "car.json", findings)
    if manifest is None:
        return list(findings)
    for ptr, msg in check_schema(manifest, load_schema("car")):
        findings.error("schema", "car.json", "%s: %s" % (ptr, msg))
    if not isinstance(manifest, dict):
        return list(findings)

    folder = os.path.abspath(pkg)
    folder_name = os.path.basename(folder)
    pid = manifest.get("id")
    if isinstance(pid, str) and pid != folder_name:
        findings.error("id-mismatch", "car.json", "The id \"%s\" differs from the folder name \"%s\". Rename the folder or change the id so that they are equal." % (pid, folder_name))

    # --- class
    cls = None
    class_id = manifest.get("class")
    if isinstance(class_id, str) and re.match(r"^[a-z][a-z0-9]*$", class_id):
        cfile = find_class(pkg, class_id, classes_dir)
        if cfile is None:
            where = str(classes_dir) if classes_dir is not None else "../../classes and ../classes"
            findings.error("class-unknown", "car.json", "The class \"%s\" has no class file %s.json (looked in %s). Check the spelling of `class` in car.json or add the class file." % (class_id, class_id, where))
        else:
            probe = Findings()
            data = read_json(cfile, cfile.name, probe)
            if data is None or check_schema(data, load_schema("class")):
                findings.error("class-unknown", "car.json", "The class file %s exists but is not valid; run this validator on it first." % cfile)
            else:
                cls = data

    # --- files named by the manifest
    named = set()
    total = 0

    def need(rel, limit, label):
        """Check that a named file exists and is small enough. Returns its Path or None."""
        nonlocal total
        named.add(rel)
        f = pkg / rel
        if not f.is_file():
            findings.error("file-missing", rel, "The %s \"%s\" named in car.json does not exist in the package. Add the file or fix the path (paths are relative to the package folder, written with /)." % (label, rel))
            return None
        size = f.stat().st_size
        total += size
        if limit and size > limit:
            findings.error("file-size", rel, "%s is %.2f MiB but the %s may be at most %.2f MiB. Reduce it (fewer details, lower texture detail, optimize the PNG)." % (rel, size / MIB, label, limit / MIB))
        return f

    def need_png(rel, limit, label, expected_size, color_types, kind_text):
        f = need(rel, limit, label)
        if f is None:
            return
        with open(f, "rb") as fh:
            head = fh.read(64)
        if head[:8] != PNG_SIGNATURE:
            findings.error("file-type", rel, "%s has the extension .png but is not a PNG file. Export it again from your paint program as PNG." % rel)
            return
        hdr = read_png_header(head)
        if hdr is None:
            findings.error("png-format", rel, "%s is a PNG file with a damaged header. Export it again." % rel)
            return
        w, h, depth, ctype = hdr
        if depth != 8 or ctype not in color_types:
            findings.error("png-format", rel, "%s is a %d-bit %s PNG but the %s must be an 8-bit %s PNG. Export it again as 8 bits per channel, with %s." % (rel, depth, PNG_COLOR_NAMES.get(ctype, "color type %d" % ctype), label, kind_text[0], kind_text[1]))
        if expected_size and (w, h) != tuple(expected_size):
            code = {"livery": "livery-size", "numbers atlas": "numbers-size", "window mask": "windows-size"}[label]
            findings.error(code, rel, "%s is %d x %d pixels but the %s must be %d x %d. Resize the canvas to the exact size (do not scale the picture) and export again." % (rel, w, h, label, expected_size[0], expected_size[1]))

    rgba = ("RGBA", "an alpha channel (transparent where the paint color should show)")
    rgb_or_rgba = ("RGB or RGBA", "no palette")

    body_rel = safe_rel(dig(manifest, "models", "body"), (".glb",))
    wheel_rel = safe_rel(dig(manifest, "models", "wheel"), (".glb",))
    windows_rel = safe_rel(dig(manifest, "windows"), (".png",))
    preview_rel = safe_rel(dig(manifest, "preview"), (".jpg", ".png"))

    body_model = wheel_model = None
    if body_rel:
        f = need(body_rel, MAX_BODY_BYTES, "body model")
        if f is not None:
            body_model = load_model(f, body_rel, "body", findings)
    if wheel_rel:
        f = need(wheel_rel, MAX_WHEEL_BYTES, "wheel model")
        if f is not None:
            wheel_model = load_model(f, wheel_rel, "wheel", findings)
    if windows_rel:
        need_png(windows_rel, MAX_WINDOWS_BYTES, "window mask", WINDOWS_SIZE, (2, 6), rgb_or_rgba)

    liveries = manifest.get("liveries")
    atlas = cls["livery_atlas"] if cls else None
    seen_ids = set()
    done_numbers = set()
    if isinstance(liveries, list):
        for i, lv in enumerate(liveries):
            if not isinstance(lv, dict):
                continue
            lid = lv.get("id")
            if isinstance(lid, str):
                if lid in seen_ids:
                    findings.error("livery-duplicate", "car.json", "Two liveries share the id \"%s\". Livery ids must be unique within the package." % lid)
                seen_ids.add(lid)
            file_rel = safe_rel(lv.get("file"), (".png",))
            if file_rel:
                need_png(file_rel, MAX_LIVERY_BYTES, "livery", atlas or (2048, 2560), (6,), rgba)
            nrel = safe_rel(dig(lv, "numbers", "atlas"), (".png",))
            if nrel and nrel not in done_numbers:
                done_numbers.add(nrel)
                need_png(nrel, MAX_NUMBERS_BYTES, "numbers atlas", NUMBERS_SIZE, (6,), rgba)
            elif nrel:
                named.add(nrel)
            for key, region in (("side", SIDE_REGION), ("top", TOP_REGION)):
                pos = dig(lv, "numbers", key)
                if (isinstance(pos, list) and len(pos) == 2
                        and all(isinstance(v, int) and not isinstance(v, bool) for v in pos)):
                    max_x, max_y = region[0] - TILE, region[1] - TILE
                    if not (0 <= pos[0] <= max_x and 0 <= pos[1] <= max_y):
                        findings.error("number-tile", "car.json", "In livery \"%s\" numbers.%s = [%d, %d] puts the %d px tile outside its region (%d x %d); x must be 0 to %d and y 0 to %d. Move the tile inside the region." % (lid, key, pos[0], pos[1], TILE, region[0], region[1], max_x, max_y))

    if preview_rel:
        f = need(preview_rel, 0, "preview")
        if f is not None:
            check_preview(f, preview_rel, findings)

    if total > MAX_TOTAL_BYTES:
        findings.error("file-size", "car.json", "The files named by the manifest together are %.1f MiB, the limit is %.0f MiB. Reduce the largest files." % (total / MIB, MAX_TOTAL_BYTES / MIB))

    # --- geometry
    if cls is not None:
        if body_model is not None:
            check_body_fit(body_model, cls, body_rel, findings)
            check_shell_center(body_model, manifest.get("shell_center"), body_rel, findings)
        if wheel_model is not None:
            check_wheel(wheel_model, cls, wheel_rel, findings)

    # --- extra files
    if pkg.is_dir():
        for root, dirs, files in os.walk(pkg):
            rel_root = os.path.relpath(root, pkg)
            if rel_root == ".":
                dirs[:] = [d for d in dirs if d != "src"]
            dirs.sort()
            for name in sorted(files):
                rel = name if rel_root == "." else (Path(rel_root) / name).as_posix()
                if (rel in named or name in IGNORED_NAMES or name.endswith(IGNORED_SUFFIXES)
                        or name.startswith(IGNORED_PREFIXES)):
                    continue
                findings.warn("extra-file", rel, "The file \"%s\" is in the package but car.json does not name it, so the game will not load it. Name it in car.json or remove it (sources belong in the src/ folder)." % rel)

    # --- repository rules
    if bundled:
        if manifest.get("license") != "CC-BY-4.0":
            findings.error("bundled", "car.json", "Packages bundled in this repository must be CC-BY-4.0 but the license is %s. Set \"license\": \"CC-BY-4.0\" (SPEC 9)." % describe(manifest.get("license")))
        if "preview" not in manifest:
            findings.error("bundled", "car.json", "Packages bundled in this repository need a preview picture. Add \"preview\": \"preview.jpg\" with a picture of the car.")
    return list(findings)


def check_preview(f, rel, findings):
    data = f.read_bytes()
    kind = "png" if data[:8] == PNG_SIGNATURE else "jpeg" if data[:2] == b"\xff\xd8" else None
    if kind is None:
        findings.error("preview", rel, "%s is neither a JPEG nor a PNG picture. Save the preview as JPEG or PNG." % rel)
        return
    ext = "png" if rel.lower().endswith(".png") else "jpeg"
    if kind != ext:
        findings.error("file-type", rel, "%s has the extension of a %s file but contains a %s picture. Rename it or export it again." % (rel, ext.upper(), kind.upper()))
    size = None
    if kind == "png":
        hdr = read_png_header(data[:64])
        size = hdr[:2] if hdr else None
    else:
        size = read_jpeg_size(data)
    if size is None:
        findings.error("preview", rel, "The size of the preview %s cannot be read; the file seems damaged. Export it again." % rel)
    elif max(size) > MAX_PREVIEW_SIDE:
        findings.error("preview", rel, "The preview is %d x %d pixels; neither side may exceed %d (1280 x 720 is recommended). Scale it down." % (size[0], size[1], MAX_PREVIEW_SIDE))
    if len(data) > MAX_PREVIEW_BYTES:
        findings.error("preview", rel, "The preview is %.0f KiB but may be at most %d KiB. Scale it down or lower the JPEG quality." % (len(data) / KIB, MAX_PREVIEW_BYTES // KIB))


# ---------------------------------------------------------------------------------------------------------------
# Command line
# ---------------------------------------------------------------------------------------------------------------
def display_path(p):
    p = os.path.abspath(str(p))
    try:
        rel = os.path.relpath(p)
    except ValueError:
        return p
    return rel if not rel.startswith("..") else p


def main(argv=None):
    ap = argparse.ArgumentParser(prog="validate.py", description="Validate car packages and class files (SPEC.md, spec 1).",
                                 epilog="Exit code: 0 = no errors, 1 = errors found, 2 = usage error.")
    ap.add_argument("packages", nargs="*", metavar="PACKAGE_DIR", help="package folders to check")
    ap.add_argument("--all", action="store_true", help="check every classes/*.json and every cars/*/ of the repository")
    ap.add_argument("--root", metavar="DIR", help="repository root for --all (default: the repository of this script)")
    ap.add_argument("--classes", metavar="DIR", help="folder with class files (default: ../../classes or ../classes of the package)")
    ap.add_argument("--bundled", action="store_true", help="also apply the repository rules: license CC-BY-4.0 and a preview")
    ap.add_argument("--json", action="store_true", help="print machine-readable findings")
    ap.add_argument("-q", "--quiet", action="store_true", help="print only errors and the summary lines")
    args = ap.parse_args(argv)

    root = Path(args.root).resolve() if args.root else Path(__file__).resolve().parent.parent
    targets = []   # (kind, path)
    if args.all:
        if not (root / "classes").is_dir() and not (root / "cars").is_dir():
            ap.error("%s has neither classes/ nor cars/" % root)
        for c in sorted((root / "classes").glob("*.json")):
            targets.append(("class", c))
        cars = root / "cars"
        if cars.is_dir():
            for d in sorted(cars.iterdir()):
                if d.is_dir() and not d.name.startswith("."):
                    targets.append(("package", d))
    for p in args.packages:
        if not Path(p).is_dir():
            ap.error("%s is not a folder" % p)
        targets.append(("package", Path(p)))
    if not targets:
        ap.error("give at least one package folder or --all")

    results = []
    for kind, path in targets:
        if kind == "class":
            found = validate_class(path)
            base = path.parent
        else:
            found = validate_package(path, args.classes, args.bundled)
            base = path
        results.append((kind, path, base, found))

    n_err = sum(1 for r in results for f in r[3] if f.level == "error")
    n_warn = sum(1 for r in results for f in r[3] if f.level == "warning")
    if args.json:
        out = {"errors": n_err, "warnings": n_warn, "results": []}
        for kind, path, base, found in results:
            out["results"].append({
                "kind": kind, "path": display_path(path),
                "ok": not any(f.level == "error" for f in found),
                "findings": [f.as_dict() for f in found]})
        print(json.dumps(out, indent=2, ensure_ascii=False))
    else:
        for kind, path, base, found in results:
            errs = sum(1 for f in found if f.level == "error")
            warns = len(found) - errs
            for f in found:
                if f.level == "warning" and args.quiet:
                    continue
                label = "ERROR" if f.level == "error" else "WARN"
                print("%s %s %s: %s" % (label, f.code, display_path(Path(base) / f.file), f.message))
            print("%s %s: %d errors, %d warnings" % ("OK" if not errs else "FAIL", display_path(path), errs, warns))
        if len(results) > 1:
            print("Checked %d targets: %d errors, %d warnings" % (len(results), n_err, n_warn))
    return 1 if n_err else 0


if __name__ == "__main__":
    sys.exit(main())
