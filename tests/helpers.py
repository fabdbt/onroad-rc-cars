"""Helpers for the validator tests: read and patch glTF binary files, write minimal PNG files, build test packages."""
import json
import shutil
import struct
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
REFERENCE = ROOT / "cars" / "tc10-reference"


# --- glTF binary -----------------------------------------------------------------------------------------------
def read_glb(path):
    """Return (json dict, bytearray of the binary chunk)."""
    data = Path(path).read_bytes()
    js = binary = None
    off = 12
    while off + 8 <= len(data):
        n, kind = struct.unpack_from("<II", data, off)
        chunk = data[off + 8:off + 8 + n]
        if kind == 0x4E4F534A:
            js = json.loads(chunk.decode("utf-8"))
        elif kind == 0x004E4942:
            binary = bytearray(chunk)
        off += 8 + n
    return js, binary


def write_glb(path, js, binary):
    if js.get("buffers"):
        js["buffers"][0]["byteLength"] = len(binary)
    text = json.dumps(js, separators=(",", ":")).encode("utf-8")
    text += b" " * (-len(text) % 4)
    binary = bytes(binary) + b"\x00" * (-len(binary) % 4)
    total = 12 + 8 + len(text) + 8 + len(binary)
    out = struct.pack("<4sII", b"glTF", 2, total)
    out += struct.pack("<II", len(text), 0x4E4F534A) + text
    out += struct.pack("<II", len(binary), 0x004E4942) + binary
    Path(path).write_bytes(out)


def read_positions(js, binary, accessor):
    acc = js["accessors"][accessor]
    view = js["bufferViews"][acc["bufferView"]]
    stride = view.get("byteStride", 12)
    off = view.get("byteOffset", 0) + acc.get("byteOffset", 0)
    return [list(struct.unpack_from("<3f", binary, off + i * stride)) for i in range(acc["count"])]


def write_positions(js, binary, accessor, points):
    acc = js["accessors"][accessor]
    view = js["bufferViews"][acc["bufferView"]]
    stride = view.get("byteStride", 12)
    off = view.get("byteOffset", 0) + acc.get("byteOffset", 0)
    for i, p in enumerate(points):
        struct.pack_into("<3f", binary, off + i * stride, *p)
    acc["min"] = [min(p[k] for p in points) for k in range(3)]
    acc["max"] = [max(p[k] for p in points) for k in range(3)]


def map_positions(js, binary, fn, mesh_names=None):
    """Apply fn([x, y, z]) -> [x, y, z] to the POSITION data of the meshes (all when mesh_names is None)."""
    done = set()
    for mesh in js["meshes"]:
        if mesh_names is not None and mesh.get("name") not in mesh_names:
            continue
        for prim in mesh["primitives"]:
            acc = prim["attributes"]["POSITION"]
            if acc in done:
                continue
            done.add(acc)
            write_positions(js, binary, acc, [fn(p) for p in read_positions(js, binary, acc)])


def patch_glb(path, edit):
    """Read a .glb, call edit(js, binary) (it may change both), and write it back."""
    js, binary = read_glb(path)
    edit(js, binary)
    write_glb(path, js, binary)


def rename_material(js, old, new):
    for m in js["materials"]:
        if m.get("name") == old:
            m["name"] = new


# --- PNG -------------------------------------------------------------------------------------------------------
def _chunk(kind, data):
    body = kind + data
    return struct.pack(">I", len(data)) + body + struct.pack(">I", zlib.crc32(body) & 0xFFFFFFFF)


def write_png(path, width, height, color_type=6, depth=8, rgba=(40, 80, 120, 255)):
    """Write a valid PNG filled with one color. color_type 6 = RGBA, 2 = RGB, 0 = grayscale."""
    channels = {0: 1, 2: 3, 4: 2, 6: 4}[color_type]
    pixel = bytes(rgba[:channels]) if channels != 2 else bytes(rgba[:2])
    row = b"\x00" + pixel * width
    comp = zlib.compressobj(1)
    parts = [comp.compress(row) for _ in range(height)]
    parts.append(comp.flush())
    data = b"\x89PNG\r\n\x1a\n"
    data += _chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, depth, color_type, 0, 0, 0))
    data += _chunk(b"IDAT", b"".join(parts)) + _chunk(b"IEND", b"")
    Path(path).write_bytes(data)


# --- packages --------------------------------------------------------------------------------------------------
def make_workspace(tmp, package_id="tc10-reference", source=REFERENCE):
    """Copy a package and the class files below tmp (cars/<id>, classes/). Returns the package folder."""
    tmp = Path(tmp)
    shutil.copytree(ROOT / "classes", tmp / "classes")
    dest = tmp / "cars" / package_id
    shutil.copytree(source, dest)
    return dest


def patch_manifest(pkg, edit):
    path = Path(pkg) / "car.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    edit(data)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
