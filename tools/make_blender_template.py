"""Make the Blender starter scene of a car class (spec 1, sections 2, 3 and 5).

Run with Blender in the background:

    Blender -b -P tools/make_blender_template.py -- <class file> <output .blend> [revision]

The scene holds guide objects (collection `Guides`), an empty collection `Body` and
the role materials of SPEC.md 5.2. Everything is computed from the class file.
`revision` is an integer stored as a custom property of the scene (default 1); change
it to change the bytes of the file without changing its meaning.

The file is first saved in a neutral temporary directory and then copied to the output
path, and path-like settings are reset, so the result carries no path of the machine
it was made on.
"""
import json
import math
import os
import shutil
import sys
import tempfile

import bpy

ROLES = [  # name, indicative sRGB-ish color (r, g, b), metallic, roughness
    ("Paint", (0.75, 0.08, 0.08), 0.0, 0.22),
    ("Glass", (0.01, 0.012, 0.016), 0.0, 0.12),
    ("Paint2", (0.95, 0.95, 0.97), 0.0, 0.35),
    ("Black", (0.03, 0.03, 0.035), 0.0, 0.75),
    ("Tire", (0.045, 0.045, 0.05), 0.0, 0.88),
    ("Rim", (0.93, 0.93, 0.92), 0.0, 0.38),
    ("Nut", (0.9, 0.36, 0.06), 1.0, 0.35),
]

README = """ONROAD RC CAR TEMPLATE - class {cid}  (standard: SPEC.md, spec 1)

AXES: Blender X = car's right, Y = forward (nose at +Y), Z = up. 1 unit = 1 m.
ORIGIN: front axle center at the world origin, at wheel-center height.
        Rear axle at Y = -{wb:g}. Ground is the plane Z = {g:g}.
GUIDES: collection Guides (GUIDE_ objects) shows axles, wheels, body envelope, livery window
        and footprint. Do not model in it; it is not selectable and must not be exported.
MODEL:  put your body in collection Body (it is the active collection).
APPLY:  Object > Apply > All Transforms on every Paint or Glass object (identity transform, SPEC 5.4).
MATERIALS: name the surfaces Paint (painted shell), Glass (cabin zone), Paint2, Black.
        Wheel model: Tire, Rim, Nut. Suffixes like Paint.001 are fine. Others keep their color.
CHASSIS: objects of the hardware under the shell must be named Chassis... (SPEC 5.3).
FIT:    stay inside the envelope box; shell bottom at most {sb:g} m above ground (SPEC 5.5).
EXPORT: File > Export > glTF 2.0, format glTF Binary (.glb), Transform: +Y Up ON.
        Include: Limit to Selected Objects (select the body parts), or Limit to Active Collection
        with Body active, so the Guides are never exported.
        Mesh: Apply Modifiers ON, Normals ON. Materials: no images. Animation, cameras, lights OFF.
LIVERY: no UV unwrap needed; paint with templates/{cid}/livery-layout.png (SPEC 6).
CHECK:  python3 tools/validate.py cars/<id>
Full rules: SPEC.md.
"""


def box_edges(x0, x1, y0, y1, z0, z1):
    v = [(x, y, z) for z in (z0, z1) for y in (y0, y1) for x in (x0, x1)]
    e = [(0, 1), (2, 3), (4, 5), (6, 7), (0, 2), (1, 3), (4, 6), (5, 7), (0, 4), (1, 5), (2, 6), (3, 7)]
    return v, e, []


def mesh_object(name, verts, edges, faces, coll):
    me = bpy.data.meshes.new(name)
    me.from_pydata(verts, edges, faces)
    me.update()
    ob = bpy.data.objects.new(name, me)
    coll.objects.link(ob)
    return ob


def make_guides(c, coll):
    wb, ht = c["wheelbase"], c["half_track"]
    r, ww = c["wheel_radius"], c["wheel_width"]
    g = c["ground"]
    E, B, fp = c["body_envelope"], c["livery_box"], c["footprint"]
    objs = []

    # ground outline: plan of the livery window at Z = ground
    y0, y1 = B["front"], B["front"] - B["length"]
    hw = B["width"] / 2
    objs.append(mesh_object("GUIDE_ground", [(-hw, y0, g), (hw, y0, g), (hw, y1, g), (-hw, y1, g)],
                            [(0, 1), (1, 2), (2, 3), (3, 0)], [], coll))
    # axle lines (along X) at wheel-center height
    ext = hw + 0.02
    for nm, y in (("front", 0.0), ("rear", -wb)):
        objs.append(mesh_object("GUIDE_axle_" + nm, [(-ext, y, 0), (ext, y, 0)], [(0, 1)], [], coll))
    # center line along Y on the ground and at axle height
    objs.append(mesh_object("GUIDE_centerline", [(0, y0 + 0.03, g), (0, y1 - 0.03, g), (0, y0 + 0.03, 0), (0, y1 - 0.03, 0)],
                            [(0, 1), (2, 3)], [], coll))
    # wheels as wire cylinders (axis along X)
    n = 32
    for nm, y in (("F", 0.0), ("R", -wb)):
        for sd, sx in (("L", -1), ("R", 1)):
            verts, faces = [], []
            for side in (-1, 1):
                for i in range(n):
                    a = 2 * math.pi * i / n
                    verts.append((side * ww / 2, r * math.cos(a), r * math.sin(a)))
            for i in range(n):
                j = (i + 1) % n
                faces.append((i, j, n + j, n + i))
            faces.append(tuple(range(n)))
            faces.append(tuple(range(n, 2 * n)))
            ob = mesh_object("GUIDE_wheel_%s%s" % (nm, sd), verts, [], faces, coll)
            ob.location = (sx * ht, y, 0)
            objs.append(ob)
    # body envelope box
    v, e, f = box_edges(-E["width"] / 2, E["width"] / 2, E["front"], E["front"] - E["length"],
                        g + E["clearance"], g + E["height"])
    objs.append(mesh_object("GUIDE_body_envelope", v, e, f, coll))
    # livery window box
    v, e, f = box_edges(-hw, hw, y0, y1, g, g + B["height"])
    objs.append(mesh_object("GUIDE_livery_window", v, e, f, coll))
    # collision footprint: centered on the wheelbase, at ground level
    cy = -wb / 2
    fl, fw = fp["length"] / 2, fp["width"] / 2
    objs.append(mesh_object("GUIDE_footprint", [(-fw, cy + fl, g), (fw, cy + fl, g), (fw, cy - fl, g), (-fw, cy - fl, g)],
                            [(0, 1), (1, 2), (2, 3), (3, 0)], [], coll))
    # labels, lying on the ground and readable from above
    for text, loc in (("FRONT", (0, y0 + 0.02, g)), ("REAR", (0, y1 - 0.02, g)),
                      ("LEFT", (-hw - 0.03, -wb / 2, g)), ("RIGHT", (hw + 0.03, -wb / 2, g))):
        cu = bpy.data.curves.new("GUIDE_text_" + text, "FONT")
        cu.body = text
        cu.size = 0.012
        cu.align_x = "CENTER"
        ob = bpy.data.objects.new("GUIDE_text_" + text, cu)
        ob.location = loc
        coll.objects.link(ob)
        objs.append(ob)
    for ob in objs:
        ob.display_type = "WIRE" if ob.type == "MESH" else "TEXTURED"
        ob.hide_select = True
        ob.hide_render = True
        ob.show_in_front = False


def make_materials():
    for name, col, metal, rough in ROLES:
        m = bpy.data.materials.new(name)
        m.diffuse_color = (col[0], col[1], col[2], 1.0)
        m.metallic, m.roughness = metal, rough
        try:
            m.use_nodes = True
            bsdf = m.node_tree.nodes.get("Principled BSDF")
            if bsdf:
                bsdf.inputs["Base Color"].default_value = (col[0], col[1], col[2], 1.0)
                bsdf.inputs["Metallic"].default_value = metal
                bsdf.inputs["Roughness"].default_value = rough
        except Exception:
            pass
        m.use_fake_user = True


def setup_viewports(c):
    """Clip range and grid scale suited to a 0.4 m object, and a start view of the car."""
    wb = c["wheelbase"]
    for screen in bpy.data.screens:
        for area in screen.areas:
            if area.type != "VIEW_3D":
                continue
            for sp in area.spaces:
                if sp.type != "VIEW_3D":
                    continue
                sp.clip_start = 0.001
                sp.clip_end = 20.0
                sp.overlay.grid_scale = 0.01
                sp.overlay.grid_subdivisions = 10
                if sp.region_3d:
                    sp.region_3d.view_location = (0.0, -wb / 2, c["ground"] / 2)
                    sp.region_3d.view_distance = 0.9


def clean_paths():
    """Reset everything that stores a path of this machine."""
    for scene in bpy.data.scenes:
        scene.render.filepath = "//"
    for screen in bpy.data.screens:
        for area in screen.areas:
            for sp in area.spaces:
                if sp.type == "FILE_BROWSER" and sp.params:
                    # The directory is a fixed-size buffer: a short string leaves the tail of the old
                    # path behind, so fill the whole buffer with neutral characters first.
                    sp.params.directory = b"//" + b"_" * 1000
                    sp.params.directory = b"//"
                    try:
                        sp.params.filename = ""
                    except Exception:
                        pass
    for lib in list(bpy.data.libraries):
        bpy.data.libraries.remove(lib)
    for img in list(bpy.data.images):
        if img.users == 0:
            bpy.data.images.remove(img)


def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    if len(argv) not in (2, 3):
        raise SystemExit("usage: Blender -b -P make_blender_template.py -- <class file> <output .blend> [revision]")
    with open(argv[0], encoding="utf-8") as f:
        c = json.load(f)
    out = os.path.abspath(argv[1])
    revision = int(argv[2]) if len(argv) == 3 else 1

    # factory settings and an empty file: no default objects, and none of the user's folder history
    bpy.ops.wm.read_factory_settings(use_empty=True)
    # (anything left over from the default scene is removed below)
    for ob in list(bpy.data.objects):
        bpy.data.objects.remove(ob)
    for coll in list(bpy.data.collections):
        bpy.data.collections.remove(coll)
    for block in (bpy.data.meshes, bpy.data.cameras, bpy.data.lights, bpy.data.materials, bpy.data.curves):
        for item in list(block):
            block.remove(item)

    scene = bpy.context.scene
    scene.name = "Car"
    us = scene.unit_settings
    us.system, us.scale_length, us.length_unit = "METRIC", 1.0, "MILLIMETERS"

    guides = bpy.data.collections.new("Guides")
    body = bpy.data.collections.new("Body")
    scene.collection.children.link(guides)
    scene.collection.children.link(body)
    make_guides(c, guides)
    guides.hide_select = True
    guides.hide_render = True
    make_materials()

    lc = bpy.context.view_layer.layer_collection.children["Body"]
    bpy.context.view_layer.active_layer_collection = lc

    txt = bpy.data.texts.new("README")
    txt.write(README.format(cid=c["id"], wb=c["wheelbase"], g=c["ground"], sb=c["body_envelope"]["shell_bottom_max"]))

    scene["onroad_class"] = c["id"]
    scene["onroad_spec"] = int(c["spec"])
    scene["onroad_template_revision"] = revision
    for key in ("wheelbase", "half_track", "wheel_radius", "wheel_width", "ground"):
        scene["class_" + key] = float(c[key])
    for key in ("body_envelope", "livery_box", "footprint"):
        for k, v in c[key].items():
            scene["class_%s_%s" % (key, k)] = float(v)

    setup_viewports(c)
    clean_paths()

    tmp = tempfile.mkdtemp(prefix="tpl")
    try:
        tmp_file = os.path.join(tmp, "starter.blend")
        bpy.ops.wm.save_as_mainfile(filepath=tmp_file, compress=True, relative_remap=False)
        os.makedirs(os.path.dirname(out), exist_ok=True)
        shutil.copyfile(tmp_file, out)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print("wrote %s (%d bytes)" % (out, os.path.getsize(out)))


main()
